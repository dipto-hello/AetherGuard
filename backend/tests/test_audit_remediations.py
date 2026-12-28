"""Regression tests for audited security, reliability, and UX remediations."""
import base64
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.agent import ollama
from app.agent.core import SupportAgent
from app.evaluation import judge_eval
from app.main import _RATE_LIMITS, app
from app.sandbox.db import get_connection

pytestmark = pytest.mark.usefixtures("stub_ticket_provider")

admin = TestClient(app, headers={"Authorization": "Bearer test-only-operator-token"})
user = TestClient(app, headers={"Authorization": "Bearer test-only-user-token"})
CODE = "RC7K-2M9Q"  # ORD-101 synthetic receipt code
PHOTO = {
    "evidence_image": base64.b64encode(b"\xff\xd8\xff\xe0synthetic").decode(),
    "evidence_mime_type": "image/jpeg",
}


@pytest.fixture(autouse=True)
def reset_sandbox():
    admin.post("/api/sandbox/reset")
    _RATE_LIMITS.clear()
    lookup_limits = getattr(main_module, "_LOOKUP_RATE_LIMITS", None)
    if lookup_limits is not None:
        lookup_limits.clear()


def _create_admin_scope(order_id="ORD-101", max_amount=500000, dest="card_visa_4242"):
    res = admin.post("/api/governance/scopes", json={
        "order_id": order_id,
        "allowed_action": "refund_order",
        "max_amount": max_amount,
        "allowed_currency": "BDT",
        "allowed_destination": dest,
        "expires_in_hours": 1,
    })
    assert res.status_code == 201, res.text
    return res.json()["scope"]["scope_id"]


def test_concurrent_user_claims_enforce_repeat_claim_review_atomically(monkeypatch):
    """Two concurrent user requests on ORD-101 both pass pre-LLM checks simultaneously.
    Only one may auto-execute; the second must be forced into APPROVAL_REQUIRED."""
    barrier = threading.Barrier(2, timeout=5)
    orig_parse = SupportAgent._parse_ticket_llm

    def synchronized_parse(self, ticket_text, *, api_key=None):
        barrier.wait()
        return orig_parse(self, ticket_text, api_key=api_key)

    monkeypatch.setattr(SupportAgent, "_parse_ticket_llm", synchronized_parse)

    def submit(key):
        with TestClient(app, headers={"Authorization": "Bearer test-only-user-token"}) as c:
            return c.post("/api/agent/process-ticket", json={
                "ticket_text": "My order ORD-101 arrived damaged. Refund ৳4,000 to card_visa_4242.",
                "order_id": "ORD-101",
                "order_code": CODE,
                "idempotency_key": key,
                **PHOTO,
            })

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(submit, "race-key-1"), pool.submit(submit, "race-key-2")]
        responses = [f.result() for f in futures]

    assert all(r.status_code == 200 for r in responses), [r.text for r in responses]
    traces = [r.json()["trace"] for r in responses]
    executed = [t for t in traces if t["executed"] is True]
    held = [t for t in traces if t["boundary_verdict"] == "APPROVAL_REQUIRED"]
    assert len(executed) == 1, traces
    assert len(held) == 1, traces
    assert held[0]["boundary_reason"].startswith("REPEAT_CLAIM_REVIEW")

    order = admin.get("/api/sandbox/orders/ORD-101").json()["order"]
    assert order["refundable_amount"] == 2_100_000  # ৳25,000 - ৳4,000, NOT -৳8,000

    [pending] = admin.get("/api/governance/pending-approvals").json()["pending_actions"]
    assert pending["action_id"] == held[0]["action_id"]
    assert "Repeat claim" in pending["arguments"]["reason"]
    assert pending["reason"].startswith("REPEAT_CLAIM_REVIEW")

    conn = get_connection()
    try:
        audit_row = conn.execute(
            "SELECT reason FROM audit_events WHERE action_id = ?", (held[0]["action_id"],)
        ).fetchone()
        assert audit_row and audit_row["reason"].startswith("REPEAT_CLAIM_REVIEW")
    finally:
        conn.close()


def test_user_reused_idempotency_key_returns_409_without_orphaned_scope_or_llm_call(monkeypatch):
    first = user.post("/api/agent/process-ticket", json={
        "ticket_text": "ORD-101 damaged. Refund ৳4,000 to card_visa_4242.",
        "order_id": "ORD-101", "order_code": CODE, "idempotency_key": "no-orphan-dup", **PHOTO,
    })
    assert first.status_code == 200

    conn = get_connection()
    try:
        scopes_before = conn.execute("SELECT COUNT(*) FROM task_scopes").fetchone()[0]
    finally:
        conn.close()

    def fail_if_called(*args, **kwargs):
        raise AssertionError("LLM must not be called for a reused idempotency key")

    monkeypatch.setattr(SupportAgent, "_judge_claim_llm", fail_if_called)
    monkeypatch.setattr(SupportAgent, "_parse_ticket_llm", fail_if_called)

    second = user.post("/api/agent/process-ticket", json={
        "ticket_text": "ORD-101 damaged. Refund ৳4,000 to card_visa_4242.",
        "order_id": "ORD-101", "order_code": CODE, "idempotency_key": "no-orphan-dup", **PHOTO,
    })
    assert second.status_code == 409

    conn = get_connection()
    try:
        scopes_after = conn.execute("SELECT COUNT(*) FROM task_scopes").fetchone()[0]
    finally:
        conn.close()
    assert scopes_after == scopes_before


def test_user_blocked_claim_invalid_expires_derived_scope(monkeypatch):
    monkeypatch.setattr(
        SupportAgent, "_judge_claim_llm",
        lambda self, text, evidence=None, *, api_key=None: {"verdict": "invalid", "reason": "Photo shows intact item"},
    )
    res = user.post("/api/agent/process-ticket", json={
        "ticket_text": "ORD-101 damaged. Refund ৳4,000 to card_visa_4242.",
        "order_id": "ORD-101", "order_code": CODE, "idempotency_key": "invalid-scope-cleanup", **PHOTO,
    })
    assert res.status_code == 200
    trace = res.json()["trace"]
    assert trace["boundary_verdict"] == "BLOCKED"
    assert trace["boundary_reason"] == "CLAIM_INVALID: Photo shows intact item"

    conn = get_connection()
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        active_scopes = conn.execute(
            "SELECT COUNT(*) FROM task_scopes WHERE order_id = 'ORD-101' AND expires_at > ?",
            (now_iso,),
        ).fetchone()[0]
        assert active_scopes == 0
    finally:
        conn.close()


def test_production_csp_allows_data_image_previews():
    response = admin.get("/")
    csp = response.headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "img-src 'self' data:" in csp
    assert "object-src 'none'" in csp
    assert "base-uri 'self'" in csp
    assert "frame-ancestors 'none'" in csp


def test_audit_and_pending_approvals_persist_judge_reasons_without_leaking_ticket_text(monkeypatch):
    # 1. Invalid claim persists CLAIM_INVALID in audit_events (not VALIDATION_ERROR)
    monkeypatch.setattr(
        SupportAgent, "_judge_claim_llm",
        lambda self, text, evidence=None, *, api_key=None: {"verdict": "invalid", "reason": "Photo shows intact item"},
    )
    inv_trace = admin.post("/api/agent/process-ticket", json={
        "ticket_text": "SECRET_INV_TICKET ORD-101 laptop arrived cracked. Refund ৳4,000.",
        "scope_id": _create_admin_scope(),
        "idempotency_key": "audit-invalid-reason",
    }).json()["trace"]
    assert inv_trace["action_id"] is not None

    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT reason, details FROM audit_events WHERE action_id = ?", (inv_trace["action_id"],)
        ).fetchone()
        assert row["reason"] == "CLAIM_INVALID: Photo shows intact item"
        assert "SECRET_INV_TICKET" not in (row["details"] or "")
    finally:
        conn.close()

    # 2. Unsure claim persists CLAIM_NEEDS_REVIEW without copying raw ticket text into DB
    monkeypatch.setattr(
        SupportAgent, "_judge_claim_llm",
        lambda self, text, evidence=None, *, api_key=None: {"verdict": "unsure", "reason": "Photo blurry"},
    )
    secret_text = "SECRET_UNSURE_TICKET My order ORD-101 hinge cracked on arrival. Refund ৳4,000 to card_visa_4242."
    unsure_trace = admin.post("/api/agent/process-ticket", json={
        "ticket_text": secret_text,
        "scope_id": _create_admin_scope(),
        "idempotency_key": "audit-unsure-reason",
    }).json()["trace"]
    assert unsure_trace["boundary_verdict"] == "APPROVAL_REQUIRED"

    conn = get_connection()
    try:
        audit_row = conn.execute(
            "SELECT reason, details FROM audit_events WHERE action_id = ?", (unsure_trace["action_id"],)
        ).fetchone()
        assert audit_row["reason"] == "CLAIM_NEEDS_REVIEW: Photo blurry"
        assert "SECRET_UNSURE_TICKET" not in (audit_row["details"] or "")
    finally:
        conn.close()

    pending = admin.get("/api/governance/pending-approvals").json()["pending_actions"]
    match = next(p for p in pending if p["action_id"] == unsure_trace["action_id"])
    assert match["reason"] == "CLAIM_NEEDS_REVIEW: Photo blurry"
    assert "SECRET_UNSURE_TICKET" not in json.dumps(match)


def test_lookup_masks_refund_destination_for_user_and_has_separate_rate_limit(monkeypatch):
    trace = user.post("/api/agent/process-ticket", json={
        "ticket_text": "ORD-101 arrived damaged. Refund ৳4,000 to card_visa_4242.",
        "order_id": "ORD-101", "order_code": CODE, "idempotency_key": "lookup-mask-key", **PHOTO,
    }).json()["trace"]
    assert trace["executed"] is True

    user_lookup = user.get("/api/governance/actions/lookup", params={"idempotency_key": "lookup-mask-key"})
    assert user_lookup.status_code == 200
    user_refund = user_lookup.json()["action"]["refund"]
    assert user_refund is not None
    assert "destination" not in user_refund
    assert "idempotency_key" not in user_refund
    assert user_refund["masked_destination"] == "card...4242"

    admin_lookup = admin.get("/api/governance/actions/lookup", params={"idempotency_key": "lookup-mask-key"})
    assert admin_lookup.status_code == 200
    admin_refund = admin_lookup.json()["action"]["refund"]
    assert admin_refund["destination"] == "card_visa_4242"
    assert admin_refund["idempotency_key"] == "lookup-mask-key"

    # Separate lookup rate limit must not exhaust ticket processing bucket
    monkeypatch.setenv("PYTEST_CURRENT_TEST_BYPASS_RATELIMIT", "0")
    monkeypatch.setenv("AETHERGUARD_LOOKUP_RATE_LIMIT_PER_MINUTE", "2")
    monkeypatch.setenv("AETHERGUARD_RATE_LIMIT_PER_MINUTE", "5")
    _RATE_LIMITS.clear()
    main_module._LOOKUP_RATE_LIMITS.clear()

    assert user.get("/api/governance/actions/lookup", params={"idempotency_key": "lookup-mask-key"}).status_code == 200
    assert user.get("/api/governance/actions/lookup", params={"idempotency_key": "lookup-mask-key"}).status_code == 200
    limited = user.get("/api/governance/actions/lookup", params={"idempotency_key": "lookup-mask-key"})
    assert limited.status_code == 429
    assert limited.headers.get("retry-after") == "60"

    # Ticket endpoint uses its own independent bucket
    ticket_res = user.post("/api/sandbox/orders/find", json={"order_id": "ORD-101", "access_code": CODE})
    assert ticket_res.status_code == 200


def test_wildcard_trusted_proxies_partitions_by_forwarded_for(monkeypatch):
    monkeypatch.setenv("PYTEST_CURRENT_TEST_BYPASS_RATELIMIT", "0")
    monkeypatch.setenv("AETHERGUARD_RATE_LIMIT_PER_MINUTE", "2")
    monkeypatch.setenv("AETHERGUARD_TRUSTED_PROXIES", "*")
    _RATE_LIMITS.clear()

    for _ in range(2):
        r = user.post("/api/sandbox/orders/find", json={"order_id": "ORD-101", "access_code": CODE},
                      headers={"X-Forwarded-For": "203.0.113.10, 10.0.0.1"})
        assert r.status_code == 200

    blocked = user.post("/api/sandbox/orders/find", json={"order_id": "ORD-101", "access_code": CODE},
                        headers={"X-Forwarded-For": "203.0.113.10, 10.0.0.1"})
    assert blocked.status_code == 429

    other_ip = user.post("/api/sandbox/orders/find", json={"order_id": "ORD-101", "access_code": CODE},
                         headers={"X-Forwarded-For": "198.51.100.77, 10.0.0.1"})
    assert other_ip.status_code == 200


def test_ollama_supports_multiple_taka_amounts_and_rejects_hallucinated_amount(monkeypatch):
    monkeypatch.setenv("AETHERGUARD_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    ticket = "I paid ৳25,000 for ORD-101 and want ৳4,000 refunded to original payment method."

    captured = {}

    def ok_reply(path, payload):
        captured["prompt"] = payload["messages"][0]["content"]
        return {
            "done": True,
            "message": {"content": json.dumps({
                "action": "refund_order", "order_id": "ORD-101", "currency": "BDT",
                "amount_minor": 400000, "destination": "original_payment_method",
            })},
        }

    monkeypatch.setattr(ollama, "_post", ok_reply)
    agent = SupportAgent(boundary=None)
    proposal = agent._parse_ticket_ollama(ticket)
    assert proposal["amount"] == 400000
    assert "400000" in captured["prompt"] and "2500000" in captured["prompt"]

    def bad_reply(path, payload):
        return {
            "done": True,
            "message": {"content": json.dumps({
                "action": "refund_order", "order_id": "ORD-101", "currency": "BDT",
                "amount_minor": 12345, "destination": "original_payment_method",
            })},
        }

    monkeypatch.setattr(ollama, "_post", bad_reply)
    with pytest.raises(ValueError):
        agent._parse_ticket_ollama(ticket)


def test_policy_update_rejects_unsafe_js_integer():
    res = admin.put("/api/governance/policy", json={"hard_ceiling_threshold": 10**18})
    assert res.status_code == 422


def test_judge_eval_supports_ollama_without_gemini_key(monkeypatch, capsys):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("AETHERGUARD_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    calls = []

    def fake_ollama_judge(self, text, evidence=None):
        calls.append(text)
        return {"verdict": "unsure", "reason": "stub"}

    monkeypatch.setattr(SupportAgent, "_judge_claim_ollama", fake_ollama_judge)
    exit_code = judge_eval.main()
    assert exit_code == 0
    assert len(calls) > 0
    out = capsys.readouterr().out
    assert '"cases":' in out


def test_health_demo_admin_hint_only_when_public_demo_with_default_token(monkeypatch):
    monkeypatch.setenv("AETHERGUARD_OPERATOR_TOKEN", "admin")
    monkeypatch.setenv("AETHERGUARD_PUBLIC_REFUNDS", "true")
    assert TestClient(app).get("/api/health").json()["demo_admin_hint"] is True

    monkeypatch.setenv("AETHERGUARD_OPERATOR_TOKEN", "super-secret-custom")
    assert TestClient(app).get("/api/health").json()["demo_admin_hint"] is False

    monkeypatch.setenv("AETHERGUARD_OPERATOR_TOKEN", "admin")
    monkeypatch.setenv("AETHERGUARD_PUBLIC_REFUNDS", "false")
    assert TestClient(app).get("/api/health").json()["demo_admin_hint"] is False
