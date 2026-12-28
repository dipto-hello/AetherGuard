"""AetherGuard Backend Application Entrypoint"""
import os
import time
from collections import defaultdict
from contextlib import closing
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from app.auth import OperatorAuthMiddleware
from app.api.sandbox import router as sandbox_router
from app.api.governance import router as governance_router
from app.api.agent import router as agent_router
from app.api.evaluation import router as evaluation_router
from app.api.agentops import router as agentops_router
from app.sandbox.db import DEFAULT_SYNTHETIC_ORDERS, get_connection
from app.sandbox.service import find_owned_order

app = FastAPI(
    title="AetherGuard AgentOps Control Plane",
    version="0.1.0",
    description="Zero-Trust MCP Governance Boundary & Execution Firewall"
)

_RATE_LIMITS = defaultdict(list)
_LOOKUP_RATE_LIMITS = defaultdict(list)
_RATE_LIMIT_PRUNE_THRESHOLD = 1000
MAX_REQUEST_SIZE = 1_048_576  # 1 MB maximum payload limit


def _resolve_client_ip(request: Request) -> str:
    client_ip = request.client.host if request.client else "unknown"
    trusted_proxies = {p.strip() for p in os.environ.get("AETHERGUARD_TRUSTED_PROXIES", "127.0.0.1,::1").split(",") if p.strip()}
    if (client_ip in trusted_proxies or "*" in trusted_proxies) and "x-forwarded-for" in request.headers:
        forwarded = request.headers["x-forwarded-for"].split(",")[0].strip()
        if forwarded:
            client_ip = forwarded
    return client_ip


def _prune_rate_limits(buckets, now: float, window: float) -> None:
    if len(buckets) <= _RATE_LIMIT_PRUNE_THRESHOLD:
        return
    stale = [ip for ip, timestamps in buckets.items() if not any(now - t < window for t in timestamps)]
    for ip in stale:
        del buckets[ip]


def _check_rate_limit(buckets, client_ip: str, max_rpm: int, now: float, window: float = 60.0) -> bool:
    _prune_rate_limits(buckets, now, window)
    recent = [t for t in buckets.get(client_ip, []) if now - t < window]
    if not recent:
        buckets.pop(client_ip, None)
    if len(recent) >= max_rpm:
        buckets[client_ip] = recent
        return False
    recent.append(now)
    buckets[client_ip] = recent
    return True

@app.middleware('http')
async def rate_limit_and_size_guard(request: Request, call_next):
    # 1. Payload size check
    content_length = request.headers.get("content-length")
    transfer_encoding = request.headers.get("transfer-encoding", "").lower()

    if content_length is not None:
        try:
            cl = int(content_length)
            if cl < 0 or cl > MAX_REQUEST_SIZE:
                return JSONResponse(
                    status_code=413,
                    content={"detail": "Payload Too Large: Maximum allowed request size is 1MB"}
                )
        except (ValueError, TypeError):
            return JSONResponse(
                status_code=400,
                content={"detail": "Bad Request: Malformed Content-Length header"}
            )

    if "chunked" in transfer_encoding or request.method in ("POST", "PUT", "PATCH"):
        total_size = 0
        chunks = []
        async for chunk in request.stream():
            total_size += len(chunk)
            if total_size > MAX_REQUEST_SIZE:
                return JSONResponse(
                    status_code=413,
                    content={"detail": "Payload Too Large: Maximum allowed request size is 1MB"}
                )
            chunks.append(chunk)
        request._body = b"".join(chunks)

    # 2. Rate limiting for AI ticket processing (/api/agent/process-ticket) and order lookups
    # Active by default in production; allows bypassing during test runs when explicitly set to "1"
    # Order lookups share the budget so order codes cannot be guessed quickly.
    if os.environ.get("PYTEST_CURRENT_TEST_BYPASS_RATELIMIT", "0") != "1":
        path = request.url.path
        if path in ("/api/agent/process-ticket", "/api/sandbox/orders/find"):
            client_ip = _resolve_client_ip(request)
            max_rpm = int(os.environ.get("AETHERGUARD_RATE_LIMIT_PER_MINUTE", 20))
            if not _check_rate_limit(_RATE_LIMITS, client_ip, max_rpm, time.time()):
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too Many Requests: Rate limit exceeded. Please wait before retrying."},
                    headers={"Retry-After": "60"}
                )
        elif path == "/api/governance/actions/lookup":
            client_ip = _resolve_client_ip(request)
            max_lookup_rpm = int(os.environ.get("AETHERGUARD_LOOKUP_RATE_LIMIT_PER_MINUTE", 60))
            if not _check_rate_limit(_LOOKUP_RATE_LIMITS, client_ip, max_lookup_rpm, time.time()):
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too Many Requests: Rate limit exceeded. Please wait before retrying."},
                    headers={"Retry-After": "60"}
                )

    return await call_next(request)

# Added after the guard so it runs first: unauthenticated calls never buffer bodies or spend rate budget.
app.add_middleware(OperatorAuthMiddleware)

@app.middleware('http')
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'no-referrer'
    if request.url.path in ('/docs', '/redoc', '/openapi.json'):
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "img-src 'self' data: https://fastapi.tiangolo.com; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
        )
    else:
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
        )
    if request.url.path == '/api' or request.url.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    return response

app.include_router(sandbox_router)
app.include_router(governance_router)
app.include_router(agent_router)
app.include_router(evaluation_router)
app.include_router(agentops_router)

@app.get("/api/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "aetherguard-governance-engine",
        "version": "0.1.0",
        "demo_admin_hint": (
            os.environ.get("AETHERGUARD_OPERATOR_TOKEN") == "admin"
            and os.environ.get("AETHERGUARD_PUBLIC_REFUNDS") == "true"
        ),
    }

# Demo shop at /shop/, mounted before "/" so the frontend's catch-all does not shadow it.
def demo_shop_refund_status():
    """Publish only refund states for the shop's public synthetic receipts."""
    statuses = {}
    with closing(get_connection()) as conn:
        for seed in DEFAULT_SYNTHETIC_ORDERS:
            order = find_owned_order(conn, seed["id"], seed["access_code"])
            if order and order["currency"] == seed["currency"]:
                statuses[seed["id"]] = order["status"]
    return JSONResponse(statuses, headers={"Cache-Control": "no-store"})


default_demo_shop = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "demoWeb"))
demo_shop = os.environ.get("DEMO_SHOP_PATH", default_demo_shop)
if os.path.exists(demo_shop):
    app.add_api_route("/shop", lambda: RedirectResponse("/shop/"), include_in_schema=False)
    app.add_api_route("/shop/refund-status", demo_shop_refund_status, methods=["GET"], include_in_schema=False)
    app.mount("/shop", StaticFiles(directory=demo_shop, html=True), name="demo_shop")

# Mount Frontend static files for unified single-port production delivery
default_frontend_dist = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "dist"))
frontend_dist = os.environ.get("FRONTEND_DIST_PATH", default_frontend_dist)
if os.path.exists(frontend_dist):
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
