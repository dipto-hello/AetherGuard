"""TDD tests for the General AgentOps & Observability Gateway."""
import base64
import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.sandbox.db import get_connection

pytestmark = pytest.mark.usefixtures("stub_ticket_provider")

admin = TestClient(app, headers={"Authorization": "Bearer test-only-operator-token"})
user = TestClient(app, headers={"Authorization": "Bearer test-only-user-token"})
CODE = "RC7K-2M9Q"
PHOTO = {
    "evidence_image": base64.b64encode(b"\xff\xd8\xff\xe0synthetic").decode(),
    "evidence_mime_type": "image/jpeg",
}


@pytest.fixture(autouse=True)
def reset_sandbox():
    admin.post("/api/sandbox/reset")


def test_default_tools_seeded_and_custom_tool_crud():
    res = admin.get("/api/agentops/tools")
    assert res.status_code == 200, res.text
    tools = {t["tool_name"]: t for t in res.json()["tools"]}
    for name in (
        "refund_order",
        "lookup_order",
        "send_customer_email",
        "update_crm_note",
        "export_bulk_records",
    ):
        assert name in tools, f"Missing built-in tool: {name}"
        assert tools[name]["built_in"] is True

    # Cannot delete built-in tool
    del_builtin = admin.delete("/api/agentops/tools/refund_order")
    assert del_builtin.status_code == 400

    # Register custom tool
    put_res = admin.put("/api/agentops/tools/issue_store_credit", json={
        "description": "Issue promotional store credit",
        "risk_tier": "medium",
        "mode": "approval_required",
        "max_calls_per_minute": 20,
        "max_cost_micros_per_hour": 2_000_000,
        "enabled": True,
    })
    assert put_res.status_code == 200, put_res.text
    created = put_res.json()["tool"]
    assert created["tool_name"] == "issue_store_credit"
    assert created["mode"] == "approval_required"
    assert created["built_in"] is False

    # Update custom tool
    upd_res = admin.put("/api/agentops/tools/issue_store_credit", json={
        "description": "Updated store credit tool",
        "risk_tier": "low",
        "mode": "allow",
        "max_calls_per_minute": 50,
        "max_cost_micros_per_hour": 3_000_000,
        "enabled": True,
    })
    assert upd_res.status_code == 200
    assert upd_res.json()["tool"]["mode"] == "allow"

    # Delete custom tool
    del_res = admin.delete("/api/agentops/tools/issue_store_credit")
    assert del_res.status_code == 200
    after = {t["tool_name"] for t in admin.get("/api/agentops/tools").json()["tools"]}
    assert "issue_store_credit" not in after


def test_simulate_governed_tools_allow_approval_block_and_unregistered():
    # 1. allow mode executes immediately
    allow_res = admin.post("/api/agentops/simulate", json={
        "tool": "update_crm_note",
        "agent_id": "crm-bot",
        "arguments": {"ticket_id": "T-100", "note": "Customer contacted"},
        "idempotency_key": "sim-allow-1",
    })
    assert allow_res.status_code == 200, allow_res.text
    allow_data = allow_res.json()["result"]
    assert allow_data["verdict"] == "ALLOWED"
    assert allow_data["executed"] is True
    assert allow_data["trace_id"]

    # 2. approval_required holds and can be approved via existing ApprovalDesk API
    appr_res = admin.post("/api/agentops/simulate", json={
        "tool": "send_customer_email",
        "agent_id": "crm-bot",
        "arguments": {"to": "customer@example.com", "subject": "Update", "body": "Refund queued"},
        "idempotency_key": "sim-appr-1",
    })
    assert appr_res.status_code == 200, appr_res.text
    appr_data = appr_res.json()["result"]
    assert appr_data["verdict"] == "APPROVAL_REQUIRED"
    assert appr_data["pending_approval"] is True
    assert appr_data["executed"] is False

    pending = admin.get("/api/governance/pending-approvals").json()["pending_actions"]
    match = next(p for p in pending if p["action_id"] == appr_data["action_id"])
    assert match["tool"] == "send_customer_email"

    decide = admin.post(f"/api/governance/approvals/{appr_data['action_id']}/decide", json={
        "decision": "approve",
        "reviewer_id": "demo_operator",
    })
    assert decide.status_code == 200, decide.text
    assert decide.json()["result"]["status"] == "executed"

    # 3. block mode blocks cleanly
    blk_res = admin.post("/api/agentops/simulate", json={
        "tool": "export_bulk_records",
        "agent_id": "export-bot",
        "arguments": {"table": "orders", "format": "csv"},
        "idempotency_key": "sim-block-1",
    })
    assert blk_res.status_code == 200
    assert blk_res.json()["result"]["verdict"] == "BLOCKED"
    assert blk_res.json()["result"]["executed"] is False

    # 4. unregistered tool fails closed
    unreg_res = admin.post("/api/agentops/simulate", json={
        "tool": "exec_shell",
        "agent_id": "rogue-bot",
        "arguments": {"cmd": "whoami"},
        "idempotency_key": "sim-unreg-1",
    })
    assert unreg_res.status_code == 200
    assert unreg_res.json()["result"]["verdict"] == "BLOCKED"
    assert unreg_res.json()["result"]["executed"] is False


def test_ticket_processing_records_traces_spans_metrics_and_otlp_without_leaking_ticket():
    secret = "PRIVATE_TRACE_CANARY_9911"
    resp = user.post("/api/agent/process-ticket", json={
        "ticket_text": f"{secret} My order ORD-101 arrived damaged. Refund ৳4,000 to card_visa_4242.",
        "order_id": "ORD-101",
        "order_code": CODE,
        "idempotency_key": "obs-ticket-1",
        **PHOTO,
    })
    assert resp.status_code == 200, resp.text
    trace = resp.json()["trace"]
    assert trace["executed"] is True
    assert "telemetry" in trace
    assert trace["telemetry"]["latency_ms"] >= 0
    assert trace["telemetry"]["trace_id"]

    # Check traces & spans endpoint
    traces_res = admin.get("/api/agentops/traces")
    assert traces_res.status_code == 200
    traces = traces_res.json()["traces"]
    assert len(traces) >= 1
    assert secret not in json.dumps(traces)
    span_names = {s["name"] for s in traces[0]["spans"]}
    assert {"claim_judge", "llm_proposal", "policy_firewall"} <= span_names

    # Ensure DB tables do not contain raw ticket text
    conn = get_connection()
    try:
        for table in ("agent_traces", "trace_spans"):
            rows = conn.execute(f"SELECT * FROM {table}").fetchall()
            assert all(secret not in str(tuple(r)) for r in rows)
    finally:
        conn.close()

    # Check metrics summary
    metrics_res = admin.get("/api/agentops/metrics")
    assert metrics_res.status_code == 200
    m = metrics_res.json()["metrics"]
    assert m["total_traces"] >= 1
    assert m["p50_latency_ms"] >= 0
    assert m["p95_latency_ms"] >= m["p50_latency_ms"]
    assert "total_cost_micros" in m
    assert "by_tool" in m
    assert "circuit_breakers" in m

    # Check OTLP/JSON export
    otlp_res = admin.get("/api/agentops/traces/export/otlp")
    assert otlp_res.status_code == 200
    otlp = otlp_res.json()
    spans = otlp["resourceSpans"][0]["scopeSpans"][0]["spans"]
    assert len(spans) >= 3
    first = spans[0]
    for field in ("traceId", "spanId", "name", "startTimeUnixNano", "endTimeUnixNano", "attributes", "status"):
        assert field in first
    assert secret not in json.dumps(otlp)


def test_circuit_breaker_auto_trips_and_recovers_on_reset():
    # Configure failure_threshold=2 on runaway-bot
    cfg = admin.put("/api/agentops/circuit-breakers/runaway-bot", json={
        "failure_threshold": 2,
        "hourly_cost_limit_micros": 5_000_000,
    })
    assert cfg.status_code == 200, cfg.text

    # Trigger 2 blocked calls
    for idx in (1, 2):
        r = admin.post("/api/agentops/simulate", json={
            "tool": "export_bulk_records",
            "agent_id": "runaway-bot",
            "arguments": {"table": "users"},
            "idempotency_key": f"cb-fail-{idx}",
        })
        assert r.status_code == 200
        assert r.json()["result"]["verdict"] == "BLOCKED"

    # 3rd call (even to allow tool) must be blocked by open circuit breaker
    blocked_by_cb = admin.post("/api/agentops/simulate", json={
        "tool": "update_crm_note",
        "agent_id": "runaway-bot",
        "arguments": {"ticket_id": "T-1", "note": "Should be stopped"},
        "idempotency_key": "cb-open-block",
    })
    assert blocked_by_cb.status_code == 200
    assert blocked_by_cb.json()["result"]["verdict"] == "BLOCKED"
    assert "CIRCUIT_BREAKER_OPEN" in blocked_by_cb.json()["result"]["reason"]

    # Reset breaker -> controlled recovery
    rst = admin.post("/api/agentops/circuit-breakers/runaway-bot/reset")
    assert rst.status_code == 200
    assert rst.json()["circuit_breaker"]["state"] == "closed"
    assert rst.json()["circuit_breaker"]["consecutive_failures"] == 0

    recovered = admin.post("/api/agentops/simulate", json={
        "tool": "update_crm_note",
        "agent_id": "runaway-bot",
        "arguments": {"ticket_id": "T-2", "note": "Recovered"},
        "idempotency_key": "cb-recovered",
    })
    assert recovered.status_code == 200
    assert recovered.json()["result"]["verdict"] == "ALLOWED"
    assert recovered.json()["result"]["executed"] is True


def test_manual_kill_switch_blocks_support_agent_tickets_until_reset():
    trip = admin.post("/api/agentops/circuit-breakers/support-agent/trip", json={
        "reason": "Emergency operator stop",
    })
    assert trip.status_code == 200
    assert trip.json()["circuit_breaker"]["state"] == "open"

    res = user.post("/api/agent/process-ticket", json={
        "ticket_text": "My order ORD-101 arrived damaged. Refund ৳4,000 to card_visa_4242.",
        "order_id": "ORD-101",
        "order_code": CODE,
        "idempotency_key": "kill-switch-ticket",
        **PHOTO,
    })
    assert res.status_code == 200
    trace = res.json()["trace"]
    assert trace["boundary_verdict"] == "BLOCKED"
    assert "CIRCUIT_BREAKER_OPEN" in trace["boundary_reason"]
    assert trace["executed"] is False

    admin.post("/api/agentops/circuit-breakers/support-agent/reset")
    after = user.post("/api/agent/process-ticket", json={
        "ticket_text": "My order ORD-101 arrived damaged. Refund ৳4,000 to card_visa_4242.",
        "order_id": "ORD-101",
        "order_code": CODE,
        "idempotency_key": "kill-switch-recovered",
        **PHOTO,
    })
    assert after.status_code == 200
    assert after.json()["trace"]["executed"] is True


def test_agentops_routes_are_admin_only():
    for method, path in (
        ("GET", "/api/agentops/metrics"),
        ("GET", "/api/agentops/traces"),
        ("GET", "/api/agentops/traces/export/otlp"),
        ("GET", "/api/agentops/tools"),
        ("PUT", "/api/agentops/tools/custom_x"),
        ("DELETE", "/api/agentops/tools/custom_x"),
        ("POST", "/api/agentops/simulate"),
        ("GET", "/api/agentops/circuit-breakers"),
        ("PUT", "/api/agentops/circuit-breakers/bot"),
        ("POST", "/api/agentops/circuit-breakers/bot/trip"),
        ("POST", "/api/agentops/circuit-breakers/bot/reset"),
    ):
        assert user.request(method, path).status_code == 403, (method, path)
