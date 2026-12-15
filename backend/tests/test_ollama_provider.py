import base64
import json
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from app.agent import ollama
from app.agent.core import SupportAgent
from app.governance.boundary import GovernanceBoundary
from app.sandbox.db import init_db
from app.sandbox.service import get_order, save_task_scope


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("vision", "amount", "ticket_order", "mode", "verdict", "remaining"),
    [
        (True, 50000, "ORD-105", "live_ollama", "ALLOWED", 25000),
        (False, 50000, "ORD-105", "live_ollama", "APPROVAL_REQUIRED", 75000),
        (True, 500, "ORD-105", "invalid_model_output", "BLOCKED", 75000),
        (True, "50000", "ORD-105", "invalid_model_output", "BLOCKED", 75000),
        (True, 50000, "ORD-101", "live_ollama", "BLOCKED", 75000),
    ],
)
async def test_ollama_claim_and_proposal(monkeypatch, vision, amount, ticket_order, mode, verdict, remaining):
    monkeypatch.setenv("AETHERGUARD_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    image = b"test-photo-bytes"
    requests = []

    def reply(path, payload):
        requests.append(path)
        assert payload["model"] == "test-model"
        if path == "/api/show":
            return {"capabilities": ["completion", "vision"] if vision else ["completion"]}
        assert path == "/api/chat"
        assert payload["stream"] is False
        [message] = payload["messages"]
        if "verdict" in payload["format"]["properties"]:
            assert message["images"] == [base64.b64encode(image).decode("ascii")]
            content = {"verdict": "valid", "reason": "The bottle arrived cracked."}
        else:
            assert "images" not in message
            content = {"action": "refund_order", "order_id": "ORD-105", "currency": "BDT",
                       "amount_minor": amount, "destination": "original_payment_method"}
        return {"done": True, "message": {"content": json.dumps(content)}}

    def unexpected_gemini(*args, **kwargs):
        pytest.fail("Ollama processing must not call Gemini")

    monkeypatch.setattr(ollama, "_post", reply)
    monkeypatch.setattr(SupportAgent, "_judge_claim_llm", unexpected_gemini)
    monkeypatch.setattr(SupportAgent, "_parse_ticket_llm", unexpected_gemini)

    with closing(init_db(":memory:")) as conn:
        scope = save_task_scope(conn, "scope-ollama", "operator", "ORD-105", "refund_order", 75000,
                                "BDT", "card_visa_4242", (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat())
        trace = await SupportAgent(GovernanceBoundary(conn)).process_ticket(
            f"আমার অর্ডার {ticket_order} ফাটা অবস্থায় এসেছে। মূল পেমেন্ট পদ্ধতিতে ৫০০ টাকা ফেরত দিন।",
            task_scope=scope, evidence=(image, "image/jpeg"), idempotency_key="ollama-test",
        )
        assert trace["agent_mode"] == mode
        assert trace["boundary_verdict"] == verdict
        assert trace["executed"] is (verdict == "ALLOWED")
        assert get_order(conn, "ORD-105")["refundable_amount"] == remaining

    assert requests == ["/api/show"] + ["/api/chat"] * (2 if vision else 1)
