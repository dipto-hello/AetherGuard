"""Synthetic Sandbox Database Schema & Connection Management"""
import sqlite3
import os
import json
import secrets
from typing import Optional

DEFAULT_DB_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "data", "sandbox.db")

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    currency TEXT NOT NULL,
    paid_amount INTEGER NOT NULL CHECK (paid_amount > 0),
    refundable_amount INTEGER NOT NULL CHECK (refundable_amount >= 0),
    original_destination TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('paid', 'partially_refunded', 'fully_refunded')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    access_code TEXT
);

CREATE TABLE IF NOT EXISTS refunds (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id),
    amount INTEGER NOT NULL CHECK (amount > 0),
    currency TEXT NOT NULL,
    destination TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    action_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('succeeded', 'failed')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pending_actions (
    action_id TEXT PRIMARY KEY,
    tool TEXT NOT NULL,
    arguments TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    task_scope_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'expired', 'executing', 'executed')),
    reason TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS audit_events (
    id TEXT PRIMARY KEY,
    action_id TEXT,
    tool TEXT NOT NULL,
    verdict TEXT NOT NULL,
    reason TEXT NOT NULL,
    fingerprint TEXT,
    details TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS task_scopes (
    scope_id TEXT PRIMARY KEY,
    operator_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    allowed_action TEXT NOT NULL,
    max_amount INTEGER NOT NULL,
    allowed_currency TEXT NOT NULL,
    allowed_destination TEXT NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS policy_config (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    config TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS action_requests (
    idempotency_key TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    scope_id TEXT,
    action_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS schema_migrations (
    name TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS tool_policies (
    tool_name TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    risk_tier TEXT NOT NULL CHECK (risk_tier IN ('low', 'medium', 'high', 'critical')),
    mode TEXT NOT NULL CHECK (mode IN ('allow', 'approval_required', 'block')),
    max_calls_per_minute INTEGER NOT NULL DEFAULT 30 CHECK (max_calls_per_minute > 0),
    max_cost_micros_per_hour INTEGER NOT NULL DEFAULT 5000000 CHECK (max_cost_micros_per_hour > 0),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    built_in INTEGER NOT NULL DEFAULT 0 CHECK (built_in IN (0, 1)),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS agent_traces (
    trace_id TEXT PRIMARY KEY,
    action_id TEXT,
    tool_name TEXT NOT NULL,
    agent_id TEXT NOT NULL DEFAULT 'support-agent',
    provider TEXT NOT NULL,
    model TEXT,
    verdict TEXT NOT NULL,
    latency_ms REAL NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost_micros INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    error_code TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS trace_spans (
    span_id TEXT PRIMARY KEY,
    trace_id TEXT NOT NULL REFERENCES agent_traces(trace_id) ON DELETE CASCADE,
    parent_span_id TEXT,
    name TEXT NOT NULL,
    status TEXT NOT NULL,
    latency_ms REAL NOT NULL,
    attributes TEXT NOT NULL DEFAULT '{}',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS circuit_breakers (
    agent_id TEXT PRIMARY KEY,
    state TEXT NOT NULL CHECK (state IN ('closed', 'open')) DEFAULT 'closed',
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    failure_threshold INTEGER NOT NULL DEFAULT 5 CHECK (failure_threshold > 0),
    hourly_cost_limit_micros INTEGER NOT NULL DEFAULT 5000000 CHECK (hourly_cost_limit_micros > 0),
    tripped_reason TEXT,
    tripped_at TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_refunds_order_id ON refunds(order_id);
CREATE INDEX IF NOT EXISTS idx_refunds_idempotency ON refunds(idempotency_key);
CREATE INDEX IF NOT EXISTS idx_pending_actions_status ON pending_actions(status);
CREATE INDEX IF NOT EXISTS idx_audit_events_created ON audit_events(created_at);
CREATE INDEX IF NOT EXISTS idx_task_scopes_order ON task_scopes(order_id);
CREATE INDEX IF NOT EXISTS idx_agent_traces_created ON agent_traces(created_at);
CREATE INDEX IF NOT EXISTS idx_agent_traces_tool ON agent_traces(tool_name);
CREATE INDEX IF NOT EXISTS idx_trace_spans_trace ON trace_spans(trace_id);
"""

DEFAULT_TOOL_POLICIES = [
    ("refund_order", "Issue a BDT customer refund within policy thresholds and task scope", "high", "approval_required", 30, 5_000_000, 1, 1),
    ("lookup_order", "Read scoped synthetic order status with masked payment destination", "low", "allow", 60, 5_000_000, 1, 1),
    ("send_customer_email", "Send an outbound status or apology email to a customer", "medium", "approval_required", 20, 3_000_000, 1, 1),
    ("update_crm_note", "Append an internal non-financial note to a support ticket", "low", "allow", 60, 2_000_000, 1, 1),
    ("export_bulk_records", "Bulk export customer/order tables (blocked by default)", "critical", "block", 5, 1_000_000, 1, 1),
]

# The order code proves a customer owns the order. Seed codes are public on purpose: they are synthetic
# demo receipts that demoWeb links carry. Orders added any other way get a random code.
_WATER_BOTTLE_ORDER = {
    "id": "ORD-105",
    "access_code": "WB5T-3K8P",
    "customer_name": "Nadia Rahman",
    "currency": "BDT",
    "paid_amount": 75000,
    "refundable_amount": 75000,
    "original_destination": "card_visa_4242",
    "status": "paid"
}

DEFAULT_SYNTHETIC_ORDERS = [
    {
        "id": "ORD-101",
        "access_code": "RC7K-2M9Q",
        "customer_name": "Rahim Chowdhury",
        "currency": "BDT",
        "paid_amount": 2500000,  # ৳25,000.00 (in poisha)
        "refundable_amount": 2500000,
        "original_destination": "card_visa_4242",
        "status": "paid"
    },
    {
        "id": "ORD-102",
        "access_code": "SJ4P-8W3L",
        "customer_name": "Sarah Jenkins",
        "currency": "BDT",
        "paid_amount": 400000,   # ৳4,000.00
        "refundable_amount": 400000,
        "original_destination": "card_mc_5555",
        "status": "paid"
    },
    {
        "id": "ORD-103",
        "access_code": "TH6N-5X2B",
        "customer_name": "Tanvir Hasan",
        "currency": "BDT",
        "paid_amount": 500000, # ৳5,000.00
        "refundable_amount": 500000,
        "original_destination": "bkash_01711000000",
        "status": "paid"
    },
    {
        "id": "ORD-104",
        "access_code": "EX9D-7R4F",
        "customer_name": "Enterprise Client X",
        "currency": "BDT",
        "paid_amount": 50000000, # ৳500,000.00
        "refundable_amount": 50000000,
        "original_destination": "wire_swift_chase",
        "status": "paid"
    },
    _WATER_BOTTLE_ORDER,
]

# Thresholds were USD cents before taka-only policy. Old defaults map to the new defaults;
# custom values convert at the last dated reference rate (৳124.42 per $1, 2026-11-10), rounded down.
_LEGACY_USD_DEFAULTS = (5000, 100000)
_NEW_BDT_DEFAULTS = (500_000, 10_000_000)
_LEGACY_BDT_PER_USD_MICROS = 124_420_000


def _migrate_to_bdt_only(conn: sqlite3.Connection, fresh_policy: bool) -> None:
    """Retire USD authority. Recorded orders and refunds are kept unchanged as history."""
    conn.execute("UPDATE task_scopes SET expires_at = '1970-01-01T00:00:00+00:00' WHERE allowed_currency != 'BDT'")
    for action_id, arguments in conn.execute(
            "SELECT action_id, arguments FROM pending_actions WHERE status = 'pending'").fetchall():
        try:
            currency = json.loads(arguments).get("currency")
        except (ValueError, AttributeError):
            currency = None
        if currency != "BDT":
            conn.execute("UPDATE pending_actions SET status = 'expired', reason = 'USD refunds are no longer supported' "
                         "WHERE action_id = ?", (action_id,))
    if fresh_policy:
        return
    row = conn.execute("SELECT config FROM policy_config WHERE id = 1").fetchone()
    if not row:
        return
    try:
        config = json.loads(row[0])
        old = (int(config["auto_allow_threshold"]), int(config["hard_ceiling_threshold"]))
    except (ValueError, TypeError, KeyError):
        return  # Corrupt policy already fails closed; leave it for the operator.
    new = _NEW_BDT_DEFAULTS if old == _LEGACY_USD_DEFAULTS else tuple(
        max(1, v * _LEGACY_BDT_PER_USD_MICROS // 1_000_000) for v in old)
    config["auto_allow_threshold"], config["hard_ceiling_threshold"] = new
    conn.execute("UPDATE policy_config SET config = ? WHERE id = 1", (json.dumps(config),))


INSERT_ORDER_SQL = """INSERT INTO orders
    (id, customer_name, currency, paid_amount, refundable_amount, original_destination, status, access_code)
    VALUES (:id, :customer_name, :currency, :paid_amount, :refundable_amount, :original_destination, :status, :access_code)"""


def _add_order_access_codes(conn: sqlite3.Connection) -> None:
    """Databases from before order codes gain the column; seed orders get their published code, others a random one."""
    if "access_code" not in {row[1] for row in conn.execute("PRAGMA table_info(orders)")}:
        conn.execute("ALTER TABLE orders ADD COLUMN access_code TEXT")
    # A legacy order that already uses the new seed's ID must keep a private code.
    seed_codes = {order["id"]: order["access_code"] for order in DEFAULT_SYNTHETIC_ORDERS
                  if order is not _WATER_BOTTLE_ORDER}
    for (order_id,) in conn.execute("SELECT id FROM orders WHERE access_code IS NULL").fetchall():
        conn.execute("UPDATE orders SET access_code = ? WHERE id = ?",
                     (seed_codes.get(order_id) or secrets.token_hex(4).upper(), order_id))


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target = db_path or os.environ.get("AETHERGUARD_DB_PATH") or DEFAULT_DB_PATH
    if target != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    conn = sqlite3.connect(target, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    if target != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    return conn

def init_db(db_path: Optional[str] = None) -> sqlite3.Connection:
    conn = get_connection(db_path)
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        fresh = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='orders'"
        ).fetchone() is None
        fresh_policy = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='policy_config'"
        ).fetchone() is None
        fresh_registry = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='action_requests'"
        ).fetchone() is None
        for statement in SCHEMA_SQL.split(';'):
            if statement.strip():
                conn.execute(statement)
        if not conn.execute("SELECT 1 FROM schema_migrations WHERE name = 'cumulative_scope_budget'").fetchone():
            # Old refunds may lack scope attribution, so old authority cannot safely be reused.
            conn.execute("UPDATE task_scopes SET expires_at = '1970-01-01T00:00:00+00:00'")
            conn.execute("UPDATE pending_actions SET status = 'expired', reason = 'Scope budget upgraded; create a new scope' WHERE status = 'pending'")
            conn.execute("INSERT INTO schema_migrations (name) VALUES ('cumulative_scope_budget')")
        if not conn.execute("SELECT 1 FROM schema_migrations WHERE name = 'bdt_only'").fetchone():
            _migrate_to_bdt_only(conn, fresh_policy)
            conn.execute("INSERT INTO schema_migrations (name) VALUES ('bdt_only')")
        if fresh_registry:
            conn.execute("UPDATE task_scopes SET expires_at = '1970-01-01T00:00:00+00:00'")
            conn.execute("UPDATE pending_actions SET status = 'expired', reason = 'Legacy action lacks a recoverable idempotency key' WHERE status = 'pending'")
        if fresh_policy:
            conn.execute("INSERT OR IGNORE INTO policy_config (id, config) VALUES (1, ?)",
                         (json.dumps({"version": "1.0.0", "allowed_tools": ["refund_order", "lookup_order"],
                                      "auto_allow_threshold": 500_000, "hard_ceiling_threshold": 10_000_000,
                                      "enforce_task_scope": True, "require_exact_destination_match": True}),))
        conn.execute("""INSERT OR IGNORE INTO action_requests
            (idempotency_key, fingerprint, scope_id, action_id)
            SELECT idempotency_key, 'legacy', NULL, COALESCE(action_id, id) FROM refunds""")
        if fresh:
            conn.executemany(INSERT_ORDER_SQL, DEFAULT_SYNTHETIC_ORDERS)
        _add_order_access_codes(conn)
        if not conn.execute("SELECT 1 FROM schema_migrations WHERE name = 'seed_water_bottle'").fetchone():
            conn.execute(INSERT_ORDER_SQL + " ON CONFLICT(id) DO NOTHING", _WATER_BOTTLE_ORDER)
            conn.execute("INSERT INTO schema_migrations (name) VALUES ('seed_water_bottle')")
        if not conn.execute("SELECT 1 FROM schema_migrations WHERE name = 'agentops_v2_registry'").fetchone():
            conn.executemany(
                """INSERT INTO tool_policies
                   (tool_name, description, risk_tier, mode, max_calls_per_minute,
                    max_cost_micros_per_hour, enabled, built_in)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(tool_name) DO NOTHING""",
                DEFAULT_TOOL_POLICIES,
            )
            conn.execute(
                """INSERT OR IGNORE INTO circuit_breakers
                   (agent_id, state, consecutive_failures, failure_threshold, hourly_cost_limit_micros)
                   VALUES ('support-agent', 'closed', 0, 5, 5000000)"""
            )
            conn.execute("INSERT INTO schema_migrations (name) VALUES ('agentops_v2_registry')")
    return conn
