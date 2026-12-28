"""Deterministic policy and atomic synthetic action execution."""
import json
import sqlite3
import uuid
from typing import Any, Dict, Optional

from app.policy.models import PolicyConfig, PolicyVerdict, TaskScope, action_fingerprint
from app.policy.engine import evaluate_policy
from app.policy.storage import load_policy
from app.sandbox.service import (
    DuplicateIdempotencyError,
    execute_sandbox_refund,
    get_order,
    get_task_scope,
    order_has_earlier_claim,
    scope_refunded_amount,
)

_DEFAULT_POLICY = object()


class GovernanceBoundary:
    def __init__(self, conn: sqlite3.Connection, policy_config: Optional[PolicyConfig] = _DEFAULT_POLICY):
        self.conn = conn
        self.policy_config = policy_config

    def intercept_and_evaluate(
        self,
        action_payload: Dict[str, Any],
        task_scope: Optional[TaskScope] = None,
        *,
        require_refund_approval: bool = False,
        require_approval_on_repeat_order: bool = False,
        review_reason_override: Optional[str] = None,
        block_reason_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        tool = action_payload.get('tool', '')
        arguments = dict(action_payload.get('arguments', {}))
        idempotency_key = action_payload.get('idempotency_key') or f'idemp_{uuid.uuid4().hex}'
        action_id = f'act_{uuid.uuid4().hex}'
        scope_id = task_scope.scope_id if task_scope else None

        with self.conn:
            if not self.conn.in_transaction:
                self.conn.execute('BEGIN IMMEDIATE')
            # Legacy refunds predate the action registry; never reuse their keys.
            if self.conn.execute('SELECT 1 FROM refunds WHERE idempotency_key = ?', (idempotency_key,)).fetchone():
                raise DuplicateIdempotencyError('Idempotency key has already been used')
            if self.conn.execute('SELECT 1 FROM action_requests WHERE idempotency_key = ?', (idempotency_key,)).fetchone():
                raise DuplicateIdempotencyError('Idempotency key has already been used')

            if scope_id:
                stored_scope = get_task_scope(self.conn, scope_id)
                try:
                    task_scope = TaskScope(**stored_scope) if stored_scope else None
                except Exception:
                    task_scope = None
            order = get_order(self.conn, arguments.get('order_id')) if tool == 'refund_order' and arguments.get('order_id') else None
            policy = load_policy(self.conn) if self.policy_config is _DEFAULT_POLICY else self.policy_config
            verdict, reason = evaluate_policy(tool, arguments, order, task_scope, policy)
            if verdict != PolicyVerdict.BLOCKED and tool == 'refund_order' and task_scope:
                if scope_refunded_amount(self.conn, task_scope.scope_id) + arguments['amount'] > task_scope.max_amount:
                    verdict, reason = PolicyVerdict.BLOCKED, 'OUTSIDE_TRUSTED_TASK_SCOPE: Total refunds exceed scope maximum'
            repeat_hit = (
                tool == 'refund_order'
                and require_approval_on_repeat_order
                and bool(arguments.get('order_id'))
                and order_has_earlier_claim(self.conn, arguments['order_id'])
            )
            if verdict == PolicyVerdict.ALLOWED and tool == 'refund_order':
                if require_refund_approval:
                    verdict = PolicyVerdict.APPROVAL_REQUIRED
                    reason = review_reason_override or 'TICKET_REVIEW_REQUIRED: Confirm the customer request and exact refund'
                elif repeat_hit:
                    verdict = PolicyVerdict.APPROVAL_REQUIRED
                    reason = 'REPEAT_CLAIM_REVIEW: This order already has a refund or an open request'
                    if arguments.get('reason') in (None, '', 'Customer support refund request'):
                        arguments['reason'] = 'Repeat claim: this order already has a refund or an open request'
            elif verdict == PolicyVerdict.APPROVAL_REQUIRED and tool == 'refund_order':
                if require_refund_approval and review_reason_override:
                    reason = review_reason_override
                elif repeat_hit:
                    reason = 'REPEAT_CLAIM_REVIEW: This order already has a refund or an open request'
                    if arguments.get('reason') in (None, '', 'Customer support refund request'):
                        arguments['reason'] = 'Repeat claim: this order already has a refund or an open request'
            elif verdict == PolicyVerdict.BLOCKED and block_reason_override:
                reason = block_reason_override

            fingerprint = action_fingerprint(tool, arguments)
            try:
                self.conn.execute('INSERT INTO action_requests VALUES (?, ?, ?, ?)',
                                  (idempotency_key, fingerprint, scope_id, action_id))
            except sqlite3.IntegrityError as exc:
                raise DuplicateIdempotencyError('Idempotency key has already been used') from exc

            self.conn.execute(
                'INSERT INTO audit_events (id, action_id, tool, verdict, reason, fingerprint, details) VALUES (?, ?, ?, ?, ?, ?, ?)',
                (f'audit_{uuid.uuid4().hex[:12]}', action_id, tool, verdict.value, reason, fingerprint,
                 json.dumps({'task_scope_id': scope_id})),
            )
            result = {'verdict': verdict.value, 'reason': reason, 'executed': False,
                      'action_id': action_id, 'fingerprint': fingerprint}
            if verdict == PolicyVerdict.APPROVAL_REQUIRED:
                self.conn.execute(
                    "INSERT INTO pending_actions (action_id, tool, arguments, fingerprint, task_scope_id, status, reason) VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                    (action_id, tool, json.dumps(arguments), fingerprint, scope_id, reason),
                )
                result['pending_approval'] = True
            elif verdict == PolicyVerdict.ALLOWED and tool == 'refund_order':
                result['refund'] = execute_sandbox_refund(
                    self.conn, arguments['order_id'], arguments['amount'], arguments['currency'],
                    arguments['destination'], idempotency_key, action_id,
                )
                result['executed'] = True
            elif verdict == PolicyVerdict.ALLOWED:
                result['executed'] = True
            return result

    def evaluate_registered_tool(
        self,
        tool: str,
        arguments: Dict[str, Any],
        *,
        agent_id: str = 'gateway-agent',
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Govern any tool registered in tool_policies with circuit breaking, HITL approval, and tracing."""
        import time
        from app.observability.telemetry import (
            check_circuit_breaker,
            get_tool_policy,
            record_breaker_outcome,
            record_trace,
        )

        start = time.perf_counter()
        idempotency_key = idempotency_key or f'gw_{uuid.uuid4().hex}'
        action_id = f'act_{uuid.uuid4().hex}'
        args = dict(arguments or {})
        fingerprint = action_fingerprint(tool, args)

        with self.conn:
            if not self.conn.in_transaction:
                self.conn.execute('BEGIN IMMEDIATE')
            if self.conn.execute('SELECT 1 FROM action_requests WHERE idempotency_key = ?', (idempotency_key,)).fetchone():
                raise DuplicateIdempotencyError('Idempotency key has already been used')

            t_cb = time.perf_counter()
            tool_policy = get_tool_policy(self.conn, tool)
            cb_reason = check_circuit_breaker(self.conn, agent_id, tool, tool_policy=tool_policy)
            cb_ms = (time.perf_counter() - t_cb) * 1000.0

            t_pol = time.perf_counter()
            if cb_reason:
                verdict, reason = PolicyVerdict.BLOCKED, cb_reason
                error_code = 'CIRCUIT_BREAKER_OPEN'
            elif tool_policy is None:
                verdict, reason = PolicyVerdict.BLOCKED, f"UNREGISTERED_TOOL: Tool '{tool}' is not in the AgentOps registry"
                error_code = 'UNREGISTERED_TOOL'
            elif not tool_policy['enabled']:
                verdict, reason = PolicyVerdict.BLOCKED, f"TOOL_DISABLED: Tool '{tool}' is currently disabled"
                error_code = 'TOOL_DISABLED'
            elif tool_policy['mode'] == 'block':
                verdict, reason = PolicyVerdict.BLOCKED, f"POLICY_BLOCKED: Tool '{tool}' policy mode is block"
                error_code = 'POLICY_BLOCKED'
            elif tool_policy['mode'] == 'approval_required':
                verdict, reason = PolicyVerdict.APPROVAL_REQUIRED, f"APPROVAL_REQUIRED: Tool '{tool}' ({tool_policy['risk_tier']} risk) requires human review"
                error_code = None
            else:
                verdict, reason = PolicyVerdict.ALLOWED, f"POLICY_PERMITTED: Tool '{tool}' is allowed by registry policy"
                error_code = None
            pol_ms = (time.perf_counter() - t_pol) * 1000.0

            self.conn.execute(
                'INSERT INTO action_requests VALUES (?, ?, ?, ?)',
                (idempotency_key, fingerprint, None, action_id),
            )
            self.conn.execute(
                'INSERT INTO audit_events (id, action_id, tool, verdict, reason, fingerprint, details) VALUES (?, ?, ?, ?, ?, ?, ?)',
                (
                    f'audit_{uuid.uuid4().hex[:12]}',
                    action_id,
                    tool,
                    verdict.value,
                    reason,
                    fingerprint,
                    json.dumps({'agent_id': agent_id, 'source': 'agentops_gateway'}),
                ),
            )

            result: Dict[str, Any] = {
                'action_id': action_id,
                'tool': tool,
                'agent_id': agent_id,
                'verdict': verdict.value,
                'reason': reason,
                'fingerprint': fingerprint,
                'executed': False,
                'pending_approval': False,
            }
            if verdict == PolicyVerdict.APPROVAL_REQUIRED:
                self.conn.execute(
                    "INSERT INTO pending_actions (action_id, tool, arguments, fingerprint, task_scope_id, status, reason) VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                    (action_id, tool, json.dumps(args), fingerprint, None, reason),
                )
                result['pending_approval'] = True
            elif verdict == PolicyVerdict.ALLOWED:
                result['executed'] = True

            # Only policy/registry failures increment breaker count; do not double-trip already-open breakers.
            if error_code != 'CIRCUIT_BREAKER_OPEN':
                record_breaker_outcome(
                    self.conn,
                    agent_id,
                    is_failure=(verdict == PolicyVerdict.BLOCKED),
                    reason=reason if verdict == PolicyVerdict.BLOCKED else '',
                )

            total_ms = (time.perf_counter() - start) * 1000.0
            trace_meta = record_trace(
                self.conn,
                action_id=action_id,
                tool_name=tool,
                agent_id=agent_id,
                provider='gateway',
                model=None,
                verdict=verdict.value,
                latency_ms=total_ms,
                status='ok' if verdict != PolicyVerdict.BLOCKED else 'blocked',
                error_code=error_code,
                spans=[
                    {'name': 'circuit_breaker_check', 'status': 'blocked' if cb_reason else 'ok', 'latency_ms': cb_ms, 'attributes': {'agent_id': agent_id}},
                    {'name': 'policy_firewall', 'status': 'blocked' if verdict == PolicyVerdict.BLOCKED else 'ok', 'latency_ms': pol_ms, 'attributes': {'verdict': verdict.value}},
                    {'name': 'tool_execution', 'status': 'ok' if result['executed'] else ('pending' if result['pending_approval'] else 'blocked'), 'latency_ms': max(0.0, total_ms - cb_ms - pol_ms), 'attributes': {'executed': result['executed']}},
                ],
            )
            result['trace_id'] = trace_meta['trace_id']
            result['latency_ms'] = trace_meta['latency_ms']
            return result
