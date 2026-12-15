import re
from contextlib import closing
from fastapi.testclient import TestClient
from app.main import app
from app.sandbox.db import get_connection, init_db
from app.sandbox.service import execute_sandbox_refund

client = TestClient(app, headers={"Authorization": "Bearer test-only-operator-token"})

def test_health_check():
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "aetherguard-governance-engine"


def test_security_headers_cover_frontend_and_unauthorized_api():
    for response in (client.get('/'), TestClient(app).get('/api/sandbox/orders')):
        assert response.headers['x-content-type-options'] == 'nosniff'
        assert response.headers['x-frame-options'] == 'DENY'
        assert "frame-ancestors 'none'" in response.headers['content-security-policy']
    assert TestClient(app).get('/api/sandbox/orders').headers['cache-control'] == 'no-store'


def test_api_does_not_allow_cross_origin_browser_access():
    response = client.get('/api/sandbox/orders', headers={'Origin': 'http://localhost:5173'})
    assert 'access-control-allow-origin' not in response.headers

def test_frontend_index_served():
    response = client.get("/")
    assert response.status_code == 200
    assert "<!doctype html>" in response.text.lower()
    assert "aetherguard" in response.text.lower() or "viewport" in response.text.lower()

def test_frontend_assets_served():
    response = client.get("/")
    assets = re.findall(r'href="(/assets/[^"]+)"', response.text) + re.findall(r'src="(/assets/[^"]+)"', response.text)
    assert len(assets) > 0, "No assets found in index.html"
    for asset_path in assets:
        asset_res = client.get(asset_path)
        assert asset_res.status_code == 200
        assert len(asset_res.content) > 0


def test_demo_shop_served_at_shop():
    assert client.get("/shop", follow_redirects=False).status_code in (307, 308)
    page = client.get("/shop/")
    assert page.status_code == 200 and "Dokan Demo" in page.text
    for asset in ("app.js", "shop.js", "style.css", "orders.html", "cart.html"):
        assert client.get(f"/shop/{asset}").status_code == 200, asset
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]


def test_demo_shop_publishes_only_synthetic_refund_states(tmp_path, monkeypatch):
    path = str(tmp_path / "shop.db")
    with closing(init_db(path)) as conn:
        execute_sandbox_refund(conn, "ORD-105", 75000, "BDT", "card_visa_4242", "shop-full")
        execute_sandbox_refund(conn, "ORD-102", 10000, "BDT", "card_mc_5555", "shop-partial")
        with conn:
            conn.execute("UPDATE orders SET access_code = 'private-receipt' WHERE id = 'ORD-104'")

    monkeypatch.setattr("app.main.get_connection", lambda: get_connection(path))
    response = TestClient(app).get("/shop/refund-status")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "ORD-101": "paid", "ORD-102": "partially_refunded", "ORD-103": "paid", "ORD-105": "fully_refunded",
    }
