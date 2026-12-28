# Architecture

![System architecture](assets/system-architecture.svg)

The React console uses relative HTTP API paths. FastAPI applies a shared operator bearer-token check to protected API routes. The server stores the trusted scope and fixes the HTTP scope owner to the demo principal. A ticket and its model output supply proposed arguments.

## Execution paths

![Agent execution](assets/agent-execution.svg)

- **Ticket processing** — `api/agent.py` retrieves persisted scope and calls `agent/core.py`. For the user role it ignores client scopes (a supplied `scope_id` returns 403), requires the order code from the customer's receipt (a wrong number or code returns the same 404), and persists a fresh scope from that order record: original destination, remaining refundable balance as the maximum, BDT, one-hour expiry. Because each user request gets a fresh scope, a request on an order that already has a succeeded refund or a pending, approved, or executing action is forced into human approval (`REPEAT_CLAIM_REVIEW`), so small automatic refunds cannot add up. The selected provider's claim judge first reviews the ticket and any evidence photo, with product care notes that `agent/knowledge.py` retrieves by the product names in the ticket; an invalid judgment skips the proposal and records a blocked `CLAIM_INVALID` attempt, and an unsure judgment forces any refund the rules allow into human approval. Gemini or Ollama then proposes structured arguments. The server selects the provider at startup through its environment. The agent checks proposal consistency, then calls the in-process MCP server. Refunds within the auto-approve limit execute immediately; larger eligible refunds wait for approval. Its scoped order enrichment uses a direct database read after order and expiry checks.
- **Direct governance** — `api/governance.py` invokes `GovernanceBoundary` directly for authenticated API requests. The stdio entry point uses the MCP tool wrapper, which binds the caller through trusted launcher configuration and checks scope ownership.
- **Policy and persistence** — `governance/boundary.py` records idempotency, reloads persisted scope, evaluates the tool and arguments, enforces the cumulative budget, and records a verdict. It writes pending approvals or executes eligible refunds within the SQLite transaction. Some MCP wrapper denials occur before that transaction.
- **Evaluation** — `evaluation/runner.py` exercises synthetic cases in a separate in-memory database. Its outcomes measure those cases and do not measure live-model accuracy.

## Approval

![Approval lifecycle](assets/approval-lifecycle.svg)

`approval/service.py` verifies the stored action fingerprint and pending status. Approval reloads the active scope and current order and policy, checks the cumulative budget, then records execution and audit state in one transaction. Rejection records a terminal decision without a refund. A failed check leaves the transaction uncommitted. Scope expiry prevents execution, and schema upgrades may explicitly expire legacy pending rows.

## Data and trust

`sandbox/db.py` defines the schema and applies initialization and compatibility migrations. `orders` and `refunds` hold the synthetic ledger. `task_scopes`, `pending_actions`, `action_requests`, `policy_config`, and `audit_events` track authority, idempotency, configuration, and outcomes. `schema_migrations` tracks compatibility upgrades. SQLite connections enable foreign keys, and file databases use WAL. The ledger is taka only: refund amounts and policy limits are integer poisha, compared directly with no currency conversion, and any non-BDT refund is blocked with `UNSUPPORTED_CURRENCY`.

The one-time `bdt_only` migration upgrades databases created when USD was supported. It keeps USD orders and refunds unchanged as history; they stay visible but cannot be refunded, because policy only accepts BDT. It expires USD task scopes and pending actions that are not BDT. Policy limits were stored in USD cents: the old defaults ($50 / $1,000) become the new defaults (৳5,000 / ৳100,000), and custom limits are converted once at the last dated reference rate (৳124.42 per $1, 10 Nov 2026), rounded down. Back up the database before upgrading, and use **Reset Data** to reseed the taka sample orders.

Each order has an `access_code` that proves a customer owns it. Users find their order through `POST /api/sandbox/orders/find` and never list all orders; that route shares the ticket rate limit. On startup, databases from before this column gain it; seed orders get their published synthetic codes (also printed by `demoWeb/`) and any other order gets a random 8-character code that admins see under **Order balances**. Order data is otherwise unchanged.

The one-time `seed_water_bottle` migration adds the synthetic ORD-105 if that order number is available. Existing orders, balances, refunds, and pending requests are preserved.

The one-time `agentops_v2_registry` migration adds four additive tables (`tool_policies`, `agent_traces`, `trace_spans`, `circuit_breakers`), seeds five built-in tool policies (`refund_order`, `lookup_order`, `send_customer_email`, `update_crm_note`, `export_bulk_records`), and initializes the `support-agent` circuit breaker. All `/api/agentops/*` routes are admin-only via the default-deny middleware allowlist. Raw ticket text is never written to `agent_traces`, `trace_spans`, `audit_events`, or `pending_actions`.

The public demo shop reads `GET /shop/refund-status` for the **My orders** badges. The response contains order IDs and statuses only for rows matching a published synthetic receipt code and currency.

The HTTP token and MCP process identity are demo trust boundaries. The in-process MCP client, tool server, and SQLite access share process authority. See [Security](../SECURITY.md) before expanding the trust model.
