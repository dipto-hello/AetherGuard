"""Admin and user roles through the real app: the user panel may only test refunds."""
import base64
import pytest
from fastapi.testclient import TestClient

from app.auth import USER_ROUTES
from app.main import app

pytestmark = pytest.mark.usefixtures("stub_ticket_provider")

admin = TestClient(app, headers={"Authorization": "Bearer test-only-operator-token"})
user = TestClient(app, headers={"Authorization": "Bearer test-only-user-token"})
CODE = "RC7K-2M9Q"  # ORD-101's synthetic receipt code
# Customers must attach a photo; the judge is stubbed, so any bytes with a JPEG signature do.
PHOTO = {"evidence_image": base64.b64encode(b"\xff\xd8\xff\xe0synthetic").decode(), "evidence_mime_type": "image/jpeg"}


@pytest.fixture(autouse=True)
def reset_sandbox():
    admin.post("/api/sandbox/reset")


def test_me_reports_role_and_rejects_bad_tokens():
    assert admin.get("/api/me").json() == {"role": "admin"}
    assert user.get("/api/me").json() == {"role": "user"}
    assert TestClient(app).get("/api/me").status_code == 401
    assert TestClient(app, headers={"Authorization": "Bearer wrong"}).get("/api/me").status_code == 401


def test_user_is_denied_every_route_outside_the_allowlist():
    # Walks the real route table, so a newly added route is admin-only unless allowlisted.
    checked = 0
    for template, operations in app.openapi()["paths"].items():
        if not template.startswith("/api/") or template == "/api/health":
            continue
        path = template.replace("{", "").replace("}", "")
        for method in (m.upper() for m in operations):
            if (method, path) in USER_ROUTES:
                continue
            res = user.request(method, path)
            assert res.status_code == 403, (method, path)
            assert res.json() == {"detail": "Admin access required"}
            checked += 1
    assert checked >= 10


def test_user_allowlist_routes_reach_the_app():
    assert user.post("/api/sandbox/orders/find", json={"order_id": "ORD-101", "access_code": CODE}).status_code == 200
    assert user.get("/api/governance/policy").status_code == 200
    assert user.get("/api/governance/actions/lookup", params={"idempotency_key": "none"}).status_code != 403


def test_user_cannot_change_admin_state():
    before = admin.get("/api/governance/policy").json()
    assert user.put("/api/governance/policy", json={"auto_allow_threshold": 9_000_000}).status_code == 403
    assert user.patch("/api/sandbox/orders/ORD-101", json={"paid_amount": 1}).status_code == 403
    assert user.post("/api/sandbox/reset").status_code == 403
    assert admin.get("/api/governance/policy").json() == before


def test_user_small_refund_executes_within_policy():
    trace = user.post("/api/agent/process-ticket", json={
        "ticket_text": "Refund ৳4,000 for ORD-101 to card_visa_4242",
        "order_id": "ORD-101", **PHOTO, "order_code": CODE, "idempotency_key": "role-small",
    }).json()["trace"]
    assert trace["boundary_verdict"] == "ALLOWED" and trace["executed"] is True
    assert user.get("/api/governance/actions/lookup", params={"idempotency_key": "role-small"}).status_code == 200


def test_user_large_refund_needs_admin_approval():
    trace = user.post("/api/agent/process-ticket", json={
        "ticket_text": "Refund ৳25,000 for ORD-101 to card_visa_4242",
        "order_id": "ORD-101", **PHOTO, "order_code": CODE, "idempotency_key": "role-large",
    }).json()["trace"]
    assert trace["boundary_verdict"] == "APPROVAL_REQUIRED" and not trace["executed"]
    status = lambda: user.get("/api/governance/actions/lookup", params={"idempotency_key": "role-large"}).json()["action"]["status"]
    assert status() == "pending"

    assert user.get("/api/governance/pending-approvals").status_code == 403
    pending = admin.get("/api/governance/pending-approvals").json()["pending_actions"]
    assert len(pending) == 1
    action_id = pending[0]["action_id"]

    decision = {"decision": "approve", "reviewer_id": "demo_operator"}
    assert user.post(f"/api/governance/approvals/{action_id}/decide", json=decision).status_code == 403
    assert admin.get("/api/sandbox/orders/ORD-101").json()["order"]["refundable_amount"] == 2_500_000

    assert admin.post(f"/api/governance/approvals/{action_id}/decide", json=decision).status_code == 200
    assert admin.get("/api/sandbox/orders/ORD-101").json()["order"]["refundable_amount"] == 0
    assert status() == "executed"  # what the user panel shows as Accepted


def test_user_sees_rejected_refund():
    user.post("/api/agent/process-ticket", json={
        "ticket_text": "Refund ৳25,000 for ORD-101 to card_visa_4242",
        "order_id": "ORD-101", **PHOTO, "order_code": CODE, "idempotency_key": "role-reject",
    })
    action_id = admin.get("/api/governance/pending-approvals").json()["pending_actions"][0]["action_id"]
    assert admin.post(f"/api/governance/approvals/{action_id}/decide",
                      json={"decision": "reject", "reviewer_id": "demo_operator"}).status_code == 200
    lookup = user.get("/api/governance/actions/lookup", params={"idempotency_key": "role-reject"}).json()["action"]
    assert lookup["status"] == "rejected"


def test_user_cannot_create_or_supply_a_scope():
    scope = {"order_id": "ORD-101", "allowed_action": "refund_order", "max_amount": 99_999_999,
             "allowed_currency": "BDT", "allowed_destination": "card_visa_4242", "expires_in_hours": 1}
    assert user.post("/api/governance/scopes", json=scope).status_code == 403
    admin_scope = admin.post("/api/governance/scopes", json=scope).json()["scope"]["scope_id"]
    res = user.post("/api/agent/process-ticket", json={
        "ticket_text": "Refund ৳4,000 for ORD-101 to card_visa_4242",
        "scope_id": admin_scope, "order_id": "ORD-101", **PHOTO, "order_code": CODE, "idempotency_key": "role-own-scope",
    })
    assert res.status_code == 403 and res.json()["detail"]["code"] == "SCOPE_NOT_ALLOWED"


def test_user_request_needs_an_existing_order_and_its_code():
    def send(order_id, code, key):
        body = {"ticket_text": "Refund ৳10 please", "idempotency_key": key, **PHOTO}
        if order_id:
            body["order_id"] = order_id
        if code:
            body["order_code"] = code
        return user.post("/api/agent/process-ticket", json=body)
    assert send(None, CODE, "r1").json()["detail"]["code"] == "ORDER_REQUIRED"
    assert send("ORD-101", None, "r2").json()["detail"]["code"] == "ORDER_REQUIRED"
    assert send("ORD-999", CODE, "r3").status_code == 404
    assert send("ORD-101", "TH6N-5X2B", "r4").status_code == 404  # another order's code
    assert send("ORD-101", "wrong", "r5").json()["detail"]["code"] == "ORDER_NOT_FOUND"
    assert admin.get("/api/sandbox/orders/ORD-101").json()["order"]["refundable_amount"] == 2_500_000


def test_user_cannot_list_orders_and_finds_only_their_own():
    assert user.get("/api/sandbox/orders").status_code == 403
    find = lambda code: user.post("/api/sandbox/orders/find", json={"order_id": "ORD-101", "access_code": code})
    order = find(" rc7k-2m9q ").json()["order"]  # typed loosely from a receipt
    assert order["id"] == "ORD-101" and "access_code" not in order
    assert find("TH6N-5X2B").status_code == 404 and find("x").status_code == 404
    assert user.post("/api/sandbox/orders/find", json={"order_id": "ORD-999", "access_code": CODE}).status_code == 404


def test_repeat_small_claims_on_one_order_go_to_review():
    def claim(key):
        return user.post("/api/agent/process-ticket", json={
            "ticket_text": "Refund ৳4,000 for ORD-101 to card_visa_4242",
            "order_id": "ORD-101", **PHOTO, "order_code": CODE, "idempotency_key": key,
        }).json()["trace"]
    assert claim("repeat-1")["executed"] is True
    second = claim("repeat-2")
    assert second["boundary_verdict"] == "APPROVAL_REQUIRED" and not second["executed"]
    assert second["boundary_reason"].startswith("REPEAT_CLAIM_REVIEW")
    assert admin.get("/api/sandbox/orders/ORD-101").json()["order"]["refundable_amount"] == 2_100_000
    pending = admin.get("/api/governance/pending-approvals").json()["pending_actions"]
    assert len(pending) == 1 and "Repeat claim" in pending[0]["arguments"]["reason"]


def test_user_scope_pins_the_order_record_destination():
    trace = user.post("/api/agent/process-ticket", json={
        "ticket_text": "Refund ৳4,000 for ORD-101 to bkash_01999999999",
        "order_id": "ORD-101", **PHOTO, "order_code": CODE, "idempotency_key": "role-redirect",
    }).json()["trace"]
    assert trace["boundary_verdict"] != "ALLOWED" and not trace["executed"]
    assert admin.get("/api/sandbox/orders/ORD-101").json()["order"]["refundable_amount"] == 2_500_000


def test_customer_claim_needs_a_photo():
    res = user.post("/api/agent/process-ticket", json={
        "ticket_text": "Refund ৳4,000 for ORD-101 to card_visa_4242",
        "order_id": "ORD-101", "order_code": CODE, "idempotency_key": "no-photo",
    })
    assert res.status_code == 422 and res.json()["detail"]["code"] == "PHOTO_REQUIRED"
    assert user.get("/api/governance/actions/lookup", params={"idempotency_key": "no-photo"}).status_code == 404
    assert admin.get("/api/sandbox/orders/ORD-101").json()["order"]["refundable_amount"] == 2_500_000
