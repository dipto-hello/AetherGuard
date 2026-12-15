# Developer handover

AetherGuard demonstrates policy enforcement and human review for agent-proposed actions in a synthetic refund sandbox. Start with [Local setup](SETUP.md), then follow [Architecture](ARCHITECTURE.md) alongside the code.

| Start here | Responsibility |
| --- | --- |
| `frontend/src/App.tsx`, `api.ts` | Console, in-memory bearer token, HTTP requests |
| `frontend/src/components/` | Ticket workflow, approvals, policy, audit, evaluation, and order balance UI |
| `backend/app/main.py`, `auth.py` | HTTP routing, size limits, ticket rate limit, and operator authentication |
| `backend/app/agent/core.py`, `ollama.py`, `tickets.py` | Model selection, Gemini and Ollama integrations, and sample tickets |
| `backend/app/governance/mcp_server.py`, `boundary.py` | MCP tools, caller scope checks, verdicts, and governed execution |
| `backend/app/approval/service.py`, `policy/engine.py` | Exact-action review and deterministic policy |
| `backend/app/sandbox/db.py`, `service.py` | SQLite schema, synthetic taka orders and refunds, and compatibility migrations |

## First working session

1. Accept repository access, clone the repository, and create a branch from `main`.
2. Follow the setup guide with your own local operator token and development database. Configure Gemini or Ollama if you need live ticket proposals.
3. Open the console, review the seeded orders, and run the evaluation matrix. For a live ticket, create its authorized scope, submit the ticket, inspect the pending action, approve or reject it, and compare the audit entry and refund ledger.
4. Run backend and frontend checks before opening a pull request. Use the existing tests to locate the appropriate regression coverage.

## Maintenance

- Amounts are taka (integer poisha) only. When modifying policy, check the currency guard and cumulative scope budget at both proposal and approval.
- Reuse a stable idempotency key for retries. After an uncertain response, inspect the existing action via `GET /api/governance/actions/lookup` before making another request.
- Keep SQLite state outside Git. Back up using SQLite-aware tooling before migrations. Legacy authority may expire during initialization while recorded refunds are preserved.
- Keep API, MCP wrapper, and approval checks aligned while accounting for their different entry points. The ticket path executes refunds within the auto-approve limit immediately, like the direct API; larger eligible refunds require review.

## Current limits and next work

The console, deterministic evaluation, scope enforcement, and approval workflows have automated local coverage. Live Gemini behavior depends on account quota, model availability, and proposal quality. No production payment provider, per-user identity system, or tamper-resistant audit service is configured. The deployment design still needs persistent storage and recovery, independently authenticated operators and reviewers, proxy configuration, and an isolated execution identity. See [Security](../SECURITY.md).

## Hosted demo

`render.yaml` deploys the hackathon demo: the demo shop at `/shop/`, the customer refund form at `/`, and the admin console at `/#admin`. Its operator and user passwords (`admin`, `user`) are public on purpose so judges can sign in; anyone with the link has admin access, so use only synthetic data there and change both before any other use. The free plan has no persistent disk, so each restart or redeploy reseeds the database and loses refunds, approvals, and audit history. Behind Render's proxy the ticket rate limit may count all visitors as one client unless `AETHERGUARD_TRUSTED_PROXIES` names the proxy; this has not been verified on Render.

## Verification for this handover

The [README](../README.md#project-structure) records the latest full local run. The original handover check below is kept as a dated snapshot.


A fresh Windows install with Python 3.12 and Node.js 24 completed the frontend tests (14), lint, and production build, then the backend suite (294) and standalone approval tests (6). The backend suite includes SQLite migration and MCP stdio coverage. A loopback smoke test used a disposable database and checked UI serving, health, authentication, and four seeded orders. Live Gemini calls and the container runtime were outside this verification.
