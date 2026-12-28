"""Deterministic AgentOps telemetry, OTLP export, tool policy registry, and circuit breakers.

All stored trace attributes are strictly non-PII operational metadata (never raw ticket text).
Costs are integer micro-USD (1 USD = 1_000_000 micro-USD) to avoid floating-point drift.
"""
from __future__ import annotations

import json
import math
import sqlite3
import time
import uuid
from contextlib import nullcontext
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

# Reference per-1M-token pricing in USD (converted to integer micro-USD per token at compute time).
# Used solely for local cost estimation; clearly labeled as an estimate in UI and docs.
_MODEL_PRICING_PER_1M_USD: Dict[str, Tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-3.1-flash-lite": (0.075, 0.30),
    "gemma-4-31b-it": (0.05, 0.15),
    "ollama": (0.0, 0.0),
}
_DEFAULT_PRICING_PER_1M_USD = (0.10, 0.40)


def estimate_cost_micros(
    provider: str,
    model: Optional[str],
    input_tokens: int,
    output_tokens: int,
) -> int:
    """Estimate LLM call cost in integer micro-USD (1 USD = 1,000,000 micro-USD)."""
    in_tok = max(0, int(input_tokens or 0))
    out_tok = max(0, int(output_tokens or 0))
    if in_tok == 0 and out_tok == 0:
        return 0
    if provider == "ollama":
        return 0
    in_rate, out_rate = _MODEL_PRICING_PER_1M_USD.get(
        (model or "").strip().lower(), _DEFAULT_PRICING_PER_1M_USD
    )
    # 1 USD / 1M tokens == 1 micro-USD / token
    return int(round(in_tok * in_rate + out_tok * out_rate))


def _row_to_tool_policy(row: sqlite3.Row) -> Dict[str, Any]:
    data = dict(row)
    data["enabled"] = bool(data["enabled"])
    data["built_in"] = bool(data["built_in"])
    return data


def list_tool_policies(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute("SELECT * FROM tool_policies ORDER BY built_in DESC, tool_name ASC").fetchall()
    return [_row_to_tool_policy(r) for r in rows]


def get_tool_policy(conn: sqlite3.Connection, tool_name: str) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM tool_policies WHERE tool_name = ?", (tool_name,)).fetchone()
    return _row_to_tool_policy(row) if row else None


def upsert_tool_policy(
    conn: sqlite3.Connection,
    tool_name: str,
    description: str,
    risk_tier: str,
    mode: str,
    max_calls_per_minute: int = 30,
    max_cost_micros_per_hour: int = 5_000_000,
    enabled: bool = True,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    with nullcontext() if conn.in_transaction else conn:
        existing = conn.execute(
            "SELECT built_in FROM tool_policies WHERE tool_name = ?", (tool_name,)
        ).fetchone()
        built_in = int(existing["built_in"]) if existing else 0
        conn.execute(
            """INSERT INTO tool_policies
               (tool_name, description, risk_tier, mode, max_calls_per_minute,
                max_cost_micros_per_hour, enabled, built_in, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(tool_name) DO UPDATE SET
                 description = excluded.description,
                 risk_tier = excluded.risk_tier,
                 mode = excluded.mode,
                 max_calls_per_minute = excluded.max_calls_per_minute,
                 max_cost_micros_per_hour = excluded.max_cost_micros_per_hour,
                 enabled = excluded.enabled,
                 updated_at = excluded.updated_at""",
            (
                tool_name,
                description,
                risk_tier,
                mode,
                int(max_calls_per_minute),
                int(max_cost_micros_per_hour),
                1 if enabled else 0,
                built_in,
                now,
            ),
        )
    return get_tool_policy(conn, tool_name)  # type: ignore[return-value]


def delete_tool_policy(conn: sqlite3.Connection, tool_name: str) -> str:
    """Returns 'deleted', 'built_in', or 'not_found'."""
    with nullcontext() if conn.in_transaction else conn:
        row = conn.execute(
            "SELECT built_in FROM tool_policies WHERE tool_name = ?", (tool_name,)
        ).fetchone()
        if not row:
            return "not_found"
        if row["built_in"]:
            return "built_in"
        conn.execute("DELETE FROM tool_policies WHERE tool_name = ?", (tool_name,))
        return "deleted"


def get_or_create_circuit_breaker(conn: sqlite3.Connection, agent_id: str) -> Dict[str, Any]:
    with nullcontext() if conn.in_transaction else conn:
        conn.execute(
            """INSERT OR IGNORE INTO circuit_breakers
               (agent_id, state, consecutive_failures, failure_threshold, hourly_cost_limit_micros)
               VALUES (?, 'closed', 0, 5, 5000000)""",
            (agent_id,),
        )
    row = conn.execute("SELECT * FROM circuit_breakers WHERE agent_id = ?", (agent_id,)).fetchone()
    return dict(row)


def list_circuit_breakers(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute("SELECT * FROM circuit_breakers ORDER BY agent_id ASC").fetchall()
    return [dict(r) for r in rows]


def update_circuit_breaker(
    conn: sqlite3.Connection,
    agent_id: str,
    failure_threshold: Optional[int] = None,
    hourly_cost_limit_micros: Optional[int] = None,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    current = get_or_create_circuit_breaker(conn, agent_id)
    new_threshold = current["failure_threshold"] if failure_threshold is None else int(failure_threshold)
    new_limit = current["hourly_cost_limit_micros"] if hourly_cost_limit_micros is None else int(hourly_cost_limit_micros)
    with nullcontext() if conn.in_transaction else conn:
        conn.execute(
            """UPDATE circuit_breakers
               SET failure_threshold = ?, hourly_cost_limit_micros = ?, updated_at = ?
               WHERE agent_id = ?""",
            (new_threshold, new_limit, now, agent_id),
        )
    return get_or_create_circuit_breaker(conn, agent_id)


def trip_circuit_breaker(conn: sqlite3.Connection, agent_id: str, reason: str) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    get_or_create_circuit_breaker(conn, agent_id)
    with nullcontext() if conn.in_transaction else conn:
        conn.execute(
            """UPDATE circuit_breakers
               SET state = 'open', tripped_reason = ?, tripped_at = ?, updated_at = ?
               WHERE agent_id = ?""",
            (reason[:300], now, now, agent_id),
        )
    return get_or_create_circuit_breaker(conn, agent_id)


def reset_circuit_breaker(conn: sqlite3.Connection, agent_id: str) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    get_or_create_circuit_breaker(conn, agent_id)
    with nullcontext() if conn.in_transaction else conn:
        conn.execute(
            """UPDATE circuit_breakers
               SET state = 'closed', consecutive_failures = 0,
                   tripped_reason = NULL, tripped_at = NULL, updated_at = ?
               WHERE agent_id = ?""",
            (now, agent_id),
        )
    return get_or_create_circuit_breaker(conn, agent_id)


def check_circuit_breaker(
    conn: sqlite3.Connection,
    agent_id: str,
    tool_name: str,
    tool_policy: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """Return a CIRCUIT_BREAKER_OPEN reason string if execution must halt, else None."""
    cb = get_or_create_circuit_breaker(conn, agent_id)
    if cb["state"] == "open":
        reason = cb.get("tripped_reason") or "Breaker tripped"
        return f"CIRCUIT_BREAKER_OPEN: Agent '{agent_id}' halted ({reason})"

    # Hourly agent cost ceiling check
    cost_row = conn.execute(
        """SELECT COALESCE(SUM(estimated_cost_micros), 0) AS total_cost
           FROM agent_traces
           WHERE agent_id = ? AND created_at >= datetime('now', '-1 hour')""",
        (agent_id,),
    ).fetchone()
    if cost_row and cost_row["total_cost"] >= cb["hourly_cost_limit_micros"]:
        reason = f"Hourly cost budget exceeded ({cost_row['total_cost']} >= {cb['hourly_cost_limit_micros']} micro-USD)"
        trip_circuit_breaker(conn, agent_id, reason)
        return f"CIRCUIT_BREAKER_OPEN: Agent '{agent_id}' halted ({reason})"

    # Per-tool per-minute rate cap check (when a tool policy is supplied)
    if tool_policy:
        calls_row = conn.execute(
            """SELECT COUNT(*) AS cnt FROM agent_traces
               WHERE tool_name = ? AND created_at >= datetime('now', '-1 minute')""",
            (tool_name,),
        ).fetchone()
        if calls_row and calls_row["cnt"] >= int(tool_policy["max_calls_per_minute"]):
            return (
                f"CIRCUIT_BREAKER_OPEN: Tool '{tool_name}' exceeded "
                f"{tool_policy['max_calls_per_minute']} calls/minute"
            )
    return None


def record_breaker_outcome(
    conn: sqlite3.Connection,
    agent_id: str,
    is_failure: bool,
    reason: str = "",
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    cb = get_or_create_circuit_breaker(conn, agent_id)
    if cb["state"] == "open":
        return cb
    with nullcontext() if conn.in_transaction else conn:
        if is_failure:
            next_failures = int(cb["consecutive_failures"]) + 1
            if next_failures >= int(cb["failure_threshold"]):
                trip_reason = (reason or f"Reached {next_failures} consecutive failures")[:300]
                conn.execute(
                    """UPDATE circuit_breakers
                       SET state = 'open', consecutive_failures = ?,
                           tripped_reason = ?, tripped_at = ?, updated_at = ?
                       WHERE agent_id = ?""",
                    (next_failures, trip_reason, now, now, agent_id),
                )
            else:
                conn.execute(
                    """UPDATE circuit_breakers
                       SET consecutive_failures = ?, updated_at = ?
                       WHERE agent_id = ?""",
                    (next_failures, now, agent_id),
                )
        else:
            if cb["consecutive_failures"] != 0:
                conn.execute(
                    """UPDATE circuit_breakers
                       SET consecutive_failures = 0, updated_at = ?
                       WHERE agent_id = ?""",
                    (now, agent_id),
                )
    return get_or_create_circuit_breaker(conn, agent_id)


def record_trace(
    conn: sqlite3.Connection,
    *,
    action_id: Optional[str],
    tool_name: str,
    agent_id: str,
    provider: str,
    model: Optional[str],
    verdict: str,
    latency_ms: float,
    input_tokens: int = 0,
    output_tokens: int = 0,
    estimated_cost_micros: Optional[int] = None,
    status: str = "ok",
    error_code: Optional[str] = None,
    spans: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Persist a non-PII execution trace and its ordered spans."""
    trace_id = uuid.uuid4().hex
    cost = (
        int(estimated_cost_micros)
        if estimated_cost_micros is not None
        else estimate_cost_micros(provider, model, input_tokens, output_tokens)
    )
    lat = max(0.0, round(float(latency_ms), 2))
    with nullcontext() if conn.in_transaction else conn:
        conn.execute(
            """INSERT INTO agent_traces
               (trace_id, action_id, tool_name, agent_id, provider, model, verdict,
                latency_ms, input_tokens, output_tokens, estimated_cost_micros, status, error_code)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                trace_id,
                action_id,
                tool_name,
                agent_id,
                provider,
                model,
                verdict,
                lat,
                max(0, int(input_tokens or 0)),
                max(0, int(output_tokens or 0)),
                max(0, cost),
                status,
                error_code,
            ),
        )
        root_span_id: Optional[str] = None
        for idx, sp in enumerate(spans or []):
            span_id = uuid.uuid4().hex[:16]
            parent_id = sp.get("parent_span_id") if idx > 0 else None
            if idx == 0 and parent_id is None:
                root_span_id = span_id
            elif parent_id is None:
                parent_id = root_span_id
            attrs = sp.get("attributes") or {}
            conn.execute(
                """INSERT INTO trace_spans
                   (span_id, trace_id, parent_span_id, name, status, latency_ms, attributes)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    span_id,
                    trace_id,
                    parent_id,
                    str(sp.get("name", "step")),
                    str(sp.get("status", "ok")),
                    max(0.0, round(float(sp.get("latency_ms", 0.0)), 2)),
                    json.dumps(attrs),
                ),
            )
    return {
        "trace_id": trace_id,
        "latency_ms": lat,
        "input_tokens": max(0, int(input_tokens or 0)),
        "output_tokens": max(0, int(output_tokens or 0)),
        "estimated_cost_micros": max(0, cost),
    }


def list_traces_with_spans(conn: sqlite3.Connection, limit: int = 50) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM agent_traces ORDER BY created_at DESC, rowid DESC LIMIT ?",
        (limit,),
    ).fetchall()
    traces: List[Dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        span_rows = conn.execute(
            "SELECT * FROM trace_spans WHERE trace_id = ? ORDER BY rowid ASC",
            (item["trace_id"],),
        ).fetchall()
        spans = []
        for s in span_rows:
            sd = dict(s)
            try:
                sd["attributes"] = json.loads(sd["attributes"])
            except Exception:
                sd["attributes"] = {}
            spans.append(sd)
        item["spans"] = spans
        traces.append(item)
    return traces


def _percentile(sorted_vals: List[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil(pct * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 2)


def compute_metrics(conn: sqlite3.Connection) -> Dict[str, Any]:
    rows = conn.execute("SELECT * FROM agent_traces ORDER BY rowid DESC").fetchall()
    latencies = sorted(float(r["latency_ms"]) for r in rows)
    verdict_counts: Dict[str, int] = {"ALLOWED": 0, "APPROVAL_REQUIRED": 0, "BLOCKED": 0}
    by_tool: Dict[str, Dict[str, Any]] = {}
    total_in = 0
    total_out = 0
    total_cost = 0
    for r in rows:
        v = r["verdict"]
        verdict_counts[v] = verdict_counts.get(v, 0) + 1
        total_in += int(r["input_tokens"])
        total_out += int(r["output_tokens"])
        total_cost += int(r["estimated_cost_micros"])
        t = by_tool.setdefault(
            r["tool_name"],
            {
                "tool_name": r["tool_name"],
                "total_calls": 0,
                "allowed": 0,
                "approval_required": 0,
                "blocked": 0,
                "total_cost_micros": 0,
                "_latencies": [],
            },
        )
        t["total_calls"] += 1
        if v == "ALLOWED":
            t["allowed"] += 1
        elif v == "APPROVAL_REQUIRED":
            t["approval_required"] += 1
        elif v == "BLOCKED":
            t["blocked"] += 1
        t["total_cost_micros"] += int(r["estimated_cost_micros"])
        t["_latencies"].append(float(r["latency_ms"]))

    tool_breakdown = []
    for t in by_tool.values():
        lats = sorted(t.pop("_latencies"))
        t["avg_latency_ms"] = round(sum(lats) / len(lats), 2) if lats else 0.0
        tool_breakdown.append(t)
    tool_breakdown.sort(key=lambda x: (-x["total_calls"], x["tool_name"]))

    breakers = list_circuit_breakers(conn)
    return {
        "total_traces": len(rows),
        "verdict_counts": verdict_counts,
        "p50_latency_ms": _percentile(latencies, 0.50),
        "p95_latency_ms": _percentile(latencies, 0.95),
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "total_tokens": total_in + total_out,
        "total_cost_micros": total_cost,
        "open_circuit_breakers": sum(1 for b in breakers if b["state"] == "open"),
        "by_tool": tool_breakdown,
        "circuit_breakers": breakers,
    }


def _otlp_attr(key: str, value: Any) -> Dict[str, Any]:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    return {"key": key, "value": {"stringValue": str(value)}}


def export_otlp_json(conn: sqlite3.Connection, limit: int = 50) -> Dict[str, Any]:
    """Export recent traces and spans in standard OTLP/JSON format."""
    traces = list_traces_with_spans(conn, limit=limit)
    otlp_spans: List[Dict[str, Any]] = []
    base_ns = int(time.time() * 1_000_000_000)

    for tr in traces:
        try:
            dt = datetime.fromisoformat(str(tr["created_at"]).replace(" ", "T"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            cursor_ns = int(dt.timestamp() * 1_000_000_000)
        except Exception:
            cursor_ns = base_ns
        for sp in tr["spans"]:
            dur_ns = max(1_000, int(float(sp["latency_ms"]) * 1_000_000))
            attrs = [
                _otlp_attr("aetherguard.tool", tr["tool_name"]),
                _otlp_attr("aetherguard.agent_id", tr["agent_id"]),
                _otlp_attr("aetherguard.verdict", tr["verdict"]),
                _otlp_attr("gen_ai.system", tr["provider"]),
                _otlp_attr("gen_ai.usage.input_tokens", int(tr["input_tokens"])),
                _otlp_attr("gen_ai.usage.output_tokens", int(tr["output_tokens"])),
                _otlp_attr("aetherguard.cost_micros", int(tr["estimated_cost_micros"])),
            ]
            if tr.get("model"):
                attrs.append(_otlp_attr("gen_ai.request.model", tr["model"]))
            for k, v in (sp.get("attributes") or {}).items():
                attrs.append(_otlp_attr(f"span.{k}", v))
            span_entry: Dict[str, Any] = {
                "traceId": tr["trace_id"],
                "spanId": sp["span_id"],
                "name": sp["name"],
                "kind": 1,
                "startTimeUnixNano": str(cursor_ns),
                "endTimeUnixNano": str(cursor_ns + dur_ns),
                "attributes": attrs,
                "status": {"code": 2 if sp["status"] in ("error", "blocked") else 1},
            }
            if sp.get("parent_span_id"):
                span_entry["parentSpanId"] = sp["parent_span_id"]
            otlp_spans.append(span_entry)
            cursor_ns += dur_ns

    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        _otlp_attr("service.name", "aetherguard-agentops-gateway"),
                        _otlp_attr("service.version", "0.2.0"),
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "aetherguard.telemetry", "version": "0.2.0"},
                        "spans": otlp_spans,
                    }
                ],
            }
        ]
    }
