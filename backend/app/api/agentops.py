"""General AgentOps Gateway, Tool Policy Registry, Observability & Circuit Breaker REST API."""
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.governance.boundary import GovernanceBoundary
from app.observability.telemetry import (
    compute_metrics,
    delete_tool_policy,
    export_otlp_json,
    list_circuit_breakers,
    list_tool_policies,
    list_traces_with_spans,
    reset_circuit_breaker,
    trip_circuit_breaker,
    update_circuit_breaker,
    upsert_tool_policy,
)
from app.sandbox.db import get_connection
from app.sandbox.service import DuplicateIdempotencyError

router = APIRouter(prefix="/api/agentops", tags=["AgentOps"])


class ToolPolicyRequest(BaseModel):
    description: str = Field(..., min_length=1, max_length=240)
    risk_tier: Literal["low", "medium", "high", "critical"] = "medium"
    mode: Literal["allow", "approval_required", "block"] = "approval_required"
    max_calls_per_minute: int = Field(30, gt=0, le=10_000)
    max_cost_micros_per_hour: int = Field(5_000_000, gt=0, le=2**53 - 1)
    enabled: bool = True


class SimulateToolRequest(BaseModel):
    tool: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    agent_id: str = Field("gateway-agent", min_length=1, max_length=64)
    arguments: Dict[str, Any] = Field(default_factory=dict)
    idempotency_key: Optional[str] = Field(None, min_length=1, max_length=128)


class CircuitBreakerUpdateRequest(BaseModel):
    failure_threshold: Optional[int] = Field(None, gt=0, le=1000)
    hourly_cost_limit_micros: Optional[int] = Field(None, gt=0, le=2**53 - 1)


class CircuitBreakerTripRequest(BaseModel):
    reason: str = Field("Manually halted by operator", min_length=1, max_length=300)


@router.get("/metrics")
def get_agentops_metrics():
    conn = get_connection()
    try:
        return {"metrics": compute_metrics(conn)}
    finally:
        conn.close()


@router.get("/traces")
def get_agentops_traces(limit: int = Query(50, ge=1, le=200)):
    conn = get_connection()
    try:
        return {"traces": list_traces_with_spans(conn, limit=limit)}
    finally:
        conn.close()


@router.get("/traces/export/otlp")
def export_agentops_otlp(limit: int = Query(50, ge=1, le=200)):
    conn = get_connection()
    try:
        return export_otlp_json(conn, limit=limit)
    finally:
        conn.close()


@router.get("/tools")
def get_tools():
    conn = get_connection()
    try:
        return {"tools": list_tool_policies(conn)}
    finally:
        conn.close()


@router.put("/tools/{tool_name}")
def put_tool(tool_name: str, req: ToolPolicyRequest):
    if not tool_name or len(tool_name) > 64 or not tool_name.replace("_", "").isalnum() or not tool_name[0].isalpha():
        raise HTTPException(422, detail="Tool name must start with a letter and use lowercase letters, digits, or underscores.")
    conn = get_connection()
    try:
        tool = upsert_tool_policy(
            conn,
            tool_name=tool_name.lower(),
            description=req.description.strip(),
            risk_tier=req.risk_tier,
            mode=req.mode,
            max_calls_per_minute=req.max_calls_per_minute,
            max_cost_micros_per_hour=req.max_cost_micros_per_hour,
            enabled=req.enabled,
        )
        return {"tool": tool}
    finally:
        conn.close()


@router.delete("/tools/{tool_name}")
def remove_tool(tool_name: str):
    conn = get_connection()
    try:
        outcome = delete_tool_policy(conn, tool_name)
        if outcome == "not_found":
            raise HTTPException(404, detail="Tool policy not found.")
        if outcome == "built_in":
            raise HTTPException(400, detail="Built-in tools cannot be deleted; disable or set mode to block instead.")
        return {"status": "deleted", "tool_name": tool_name}
    finally:
        conn.close()


@router.post("/simulate")
def simulate_governed_tool(req: SimulateToolRequest):
    conn = get_connection()
    try:
        boundary = GovernanceBoundary(conn)
        result = boundary.evaluate_registered_tool(
            tool=req.tool,
            arguments=req.arguments,
            agent_id=req.agent_id,
            idempotency_key=req.idempotency_key,
        )
        return {"result": result}
    except DuplicateIdempotencyError as exc:
        raise HTTPException(409, detail={"code": "IDEMPOTENCY_KEY_REUSED", "message": str(exc)})
    finally:
        conn.close()


@router.get("/circuit-breakers")
def get_circuit_breakers():
    conn = get_connection()
    try:
        return {"circuit_breakers": list_circuit_breakers(conn)}
    finally:
        conn.close()


@router.put("/circuit-breakers/{agent_id}")
def configure_circuit_breaker(agent_id: str, req: CircuitBreakerUpdateRequest):
    conn = get_connection()
    try:
        cb = update_circuit_breaker(
            conn,
            agent_id=agent_id,
            failure_threshold=req.failure_threshold,
            hourly_cost_limit_micros=req.hourly_cost_limit_micros,
        )
        return {"circuit_breaker": cb}
    finally:
        conn.close()


@router.post("/circuit-breakers/{agent_id}/trip")
def trip_breaker(agent_id: str, req: CircuitBreakerTripRequest):
    conn = get_connection()
    try:
        cb = trip_circuit_breaker(conn, agent_id=agent_id, reason=req.reason)
        return {"circuit_breaker": cb}
    finally:
        conn.close()


@router.post("/circuit-breakers/{agent_id}/reset")
def reset_breaker(agent_id: str):
    conn = get_connection()
    try:
        cb = reset_circuit_breaker(conn, agent_id=agent_id)
        return {"circuit_breaker": cb}
    finally:
        conn.close()
