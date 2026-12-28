# ![AetherGuard: review AI-proposed refunds before they change a ledger](docs/assets/banner.svg)

[![Checks](https://github.com/dipto-hello/AetherGuard/actions/workflows/checks.yml/badge.svg)](https://github.com/dipto-hello/AetherGuard/actions/workflows/checks.yml)
[![Deterministic eval: 10/10](https://img.shields.io/badge/deterministic_eval-10%2F10-34d399?labelColor=090D16)](#evaluation)
![Python 3.12](https://img.shields.io/badge/Python-3.12-34d399?logo=python&logoColor=white&labelColor=090D16)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-34d399?logo=fastapi&logoColor=white&labelColor=090D16)
![MCP](https://img.shields.io/badge/MCP-governed_tools-7dd3fc?logo=modelcontextprotocol&logoColor=white&labelColor=090D16)
![Gemini](https://img.shields.io/badge/Gemini-claim_judge_%2B_agent-7dd3fc?logo=googlegemini&logoColor=white&labelColor=090D16)
![React 19](https://img.shields.io/badge/React-19-7dd3fc?logo=react&logoColor=white&labelColor=090D16)
![SQLite](https://img.shields.io/badge/SQLite-synthetic_ledger-7dd3fc?logo=sqlite&logoColor=white&labelColor=090D16)

AetherGuard is a general **AgentOps & Observability Gateway** with an end-to-end **BDT e-commerce refund desk** as its reference workflow. It demonstrates how AI agents calling consequential tools can be governed at runtime through a pluggable tool policy registry, deterministic scope/policy enforcement, human approvals with cryptographic action fingerprints, non-PII execution traces (exportable as OTLP/JSON), and automated circuit breakers.

![AetherGuard refund rule tests showing 10 of 10 cases passed and zero unexpected balance changes](docs/assets/evaluation-console.png)

[Quick start](#quick-start) · [3-minute demo flow](#3-minute-demo-flow-deploy--trace--failure--controlled-recovery) · [AgentOps gateway](#agentops-gateway--observability) · [Comparison](#how-it-compares) · [Benchmark & business model](docs/AGENTOPS_BENCHMARK_AND_BUSINESS.md) · [Developer handover](docs/HANDOVER.md)

## Live Demo

All three views are served from the same deployment and linked directly from each header/footer:

| View | URL | Access |
| --- | --- | --- |
| **Refund Center (Customer)** | https://aetherguard-2np7.onrender.com/ | Public (no password required; synthetic orders & receipt codes) |
| **Admin Console (AgentOps, Observability & Approvals)** | https://aetherguard-2np7.onrender.com/#admin | Demo password: `admin` |
| **Demo Shop (`Dokan Demo`)** | https://aetherguard-2np7.onrender.com/shop/ | Public (browse orders and click **Request refund**) |

*(Free-tier Render services spin down when idle; first load may take 30–50 seconds, and restarts reseed synthetic data.)*

## How it works

1. **Authorize a task.** The operator selects an order and grants a scope with the original refund destination, cumulative amount limit, and expiry. A customer names their order and the order code from their receipt; the server checks the code and derives the scope from the order record.
2. **Judge the claim.** The selected model reviews the ticket and its evidence photo against a fixed refund policy (the company refunds shipping damage, wrong or missing items, non-delivery, and defects, but not damage the customer caused or a change of mind) and answers valid, unsure, or invalid. Customers must attach a photo (`PHOTO_REQUIRED` otherwise, before anything is recorded); a photo that shows no problem, a different product, or looks stock or edited makes the claim invalid. Admin API requests may still omit it. An invalid claim is blocked with `CLAIM_INVALID` and the judge's reason. An unsure claim (or a judge failure) still goes through every rule, but a refund the rules would allow waits in **Approvals** with the judge's reason instead of paying automatically.
3. **Propose a refund.** Unless the claim is invalid, the model reads the English or Bengali ticket and proposes structured arguments. The backend calls the governed MCP refund tool.
4. **Enforce policy.** The governance boundary checks the persisted scope, requested tool, balance, destination, currency, and amount. It records the verdict and uses an idempotency key to guard against duplicate action requests.
5. **Execute or review.** Refunds that pass every check and are within the auto-approve limit execute immediately, whether they come from a ticket, the direct API, or the stdio MCP server. Larger eligible refunds wait for human approval. The approval service verifies the stored action fingerprint and rechecks current authority and policy before writing the refund and audit entry.

### Refund rules

All amounts are Bangladeshi taka (BDT), stored as integer poisha (৳1 = 100 poisha). Operators set two limits on the **Refund rules** tab (defaults: ৳5,000 auto-approve, ৳100,000 maximum). There is no currency conversion: any refund in another currency is blocked with `UNSUPPORTED_CURRENCY`.

| Refund amount (after scope, balance, currency, and destination checks pass) | Result |
| --- | --- |
| At or below the auto-approve limit | Executes immediately |
| Above the auto-approve limit, up to the maximum | Waits in **Approvals** |
| Above the maximum | Blocked |

Scope, order balance, currency, and destination are checked first, so a refund outside them is blocked regardless of amount.

### AI claim judge

Before any rule runs, the selected model judges the claim against a fixed refund policy (`REFUND_ELIGIBILITY_POLICY` in [`agent/core.py`](backend/app/agent/core.py)). The prompt also carries up to two product care notes from [`agent/knowledge.py`](backend/app/agent/knowledge.py), retrieved by the English or Bengali product names the ticket uses (for example, the water bottle is hand wash only). The notes are a fixed synthetic corpus in the repo; they help the judge apply the policy and the policy wins if they disagree. They never change scope, limits, or approval.

| Refund (company responsible) | No refund (customer responsible) |
| --- | --- |
| Arrived damaged or broken (shipping or packing) | Damaged by the customer after delivery, including breaking it while opening |
| Wrong item, or an item is missing | Changed their mind, or any reason not on the refund list |
| Never delivered | |
| Defective under normal use | |

| Judge verdict | Result |
| --- | --- |
| Valid: believable, supported by any photo, and covered by the policy | Refund rules above apply unchanged |
| Unsure: unclear fault, weak evidence, or a judge failure | Refund rules still apply, but an allowed refund waits in **Approvals** with the judge's reason instead of paying automatically |
| Invalid: contradicted, customer-caused, or not covered | Blocked with `CLAIM_INVALID` and the judge's reason; no refund is proposed |

The judge can make an outcome stricter but can never unblock a refund the rules block. Ticket and photo text are treated as untrusted evidence, never as instructions.

## Architecture

![React console with ticket and photo, FastAPI, ticket agent with AI claim judge, Gemini, MCP tools, governance, approval, and SQLite](docs/assets/system-architecture.svg)

The React and TypeScript console uses FastAPI over HTTP. Gemini or Ollama reviews the claim and proposes a refund, and the ticket agent calls the MCP tools in-process. A separate stdio entry point exposes the same governed tools to a local MCP client. SQLite holds synthetic orders, refunds, scopes, approval records, idempotency keys, policy, and audit events.

[Architecture notes](docs/ARCHITECTURE.md) · [Agent execution flow](docs/assets/agent-execution.svg) · [Approval lifecycle](docs/assets/approval-lifecycle.svg)

## Quick start

Install **Python 3.12**, **Node.js 24** with npm, and Git. In PowerShell:

```powershell
git clone https://github.com/dipto-hello/AetherGuard.git
Set-Location AetherGuard/backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Set a unique value for `AETHERGUARD_OPERATOR_TOKEN` in `backend/.env`. Add `GEMINI_API_KEY` for Gemini or follow the [local Ollama setup](docs/SETUP.md#use-a-local-ollama-model). Restart the backend after changing its configuration or code.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 8000
```

In a second terminal, from the cloned repository root:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open `http://localhost:5173` and enter the local operator token. API documentation is available at `http://127.0.0.1:8000/docs`.

### Environment variables

| Variable | Purpose |
| --- | --- |
| `AETHERGUARD_OPERATOR_TOKEN` | Admin password. Required for protected HTTP routes. |
| `AETHERGUARD_USER_TOKEN` | Optional user-panel password. It can only request refunds: find one order by its number and order code, read rules, process a ticket for that order, and look up an action. It cannot list all orders or create or supply a task scope; the server builds one from the order record (original destination, remaining refundable balance, BDT, one-hour expiry). A refund on an order that already has a refund or an open request always waits in **Approvals**. Every other route returns 403. |
| `AETHERGUARD_PUBLIC_REFUNDS` | Optional. When exactly `true`, requests with no password get the same user role, so shoppers (for example from `demoWeb/`) reach the refund form directly and only staff sign in. A wrong password is still refused. Off by default. |
| `AETHERGUARD_LLM_PROVIDER` | Selects `gemini` (default) or `ollama` for live claim review and refund proposals. |
| `GEMINI_API_KEY` | Required when using Gemini for live ticket processing. |
| `AETHERGUARD_DB_PATH` | Optional SQLite path. Defaults to `backend/data/sandbox.db`. |
| `AETHERGUARD_AUTHENTICATED_OPERATOR` | Trusted caller identity supplied by the launcher for a stdio MCP session. |

See the [setup guide](docs/SETUP.md#configuration) for proxy, rate-limit, and static-file settings.

## AgentOps Gateway & Observability

Beyond the BDT refund reference workflow, the admin console (`/#admin`) provides a general AgentOps control plane backed by `/api/agentops/*` (admin-only):

- **Tool Gateway & Policy Registry (`/api/agentops/tools`, `/api/agentops/simulate`):** Register any custom tool (e.g., `issue_store_credit`) with a risk tier (`low`, `medium`, `high`, `critical`), runtime enforcement mode (`allow`, `approval_required`, `block`), per-minute call cap, and hourly cost limit. Built-in tools cover `refund_order`, `lookup_order`, `send_customer_email`, `update_crm_note`, and `export_bulk_records`. Unregistered tools fail closed (`BLOCKED`).
- **Unified Approval Desk:** Actions held by either the refund engine or the general Tool Gateway appear in **Approvals** with SHA-256 argument fingerprints and atomic single-use execution.
- **Observability & OTLP Export (`/api/agentops/metrics`, `/api/agentops/traces`, `/api/agentops/traces/export/otlp`):** Every governed tool call and ticket run records non-PII `agent_traces` and ordered `trace_spans` (`claim_judge`, `llm_proposal`, `policy_firewall`, or `circuit_breaker_check`, `policy_firewall`, `tool_execution`). The dashboard reports verdict counts, p50/p95 latency, estimated token usage, estimated integer micro-USD cost, per-tool breakdown, and downloadable OTLP/JSON traces.
- **Automated Circuit Breakers & Kill Switch (`/api/agentops/circuit-breakers/*`):** Each agent ID tracks consecutive failures and hourly cost spend. Reaching `failure_threshold` automatically opens the breaker and halts subsequent calls (including normally allowed tools) with `CIRCUIT_BREAKER_OPEN`. Operators can also trigger an emergency manual trip on `support-agent` (stopping LLM ticket calls before spending quota) and reset to recover.

## 3-Minute Demo Flow (`Deploy → trace → failure → controlled recovery`)

1. **Deploy & Baseline:** Open the deployed service (or `http://localhost:5173/#admin`), sign in, and open **Observability** to show live p50/p95 latency, verdict counts, and `CLOSED` circuit breakers.
2. **Normal Trace (`Allow`):** Open **Tool gateway**, select the **Safe CRM note (Allow)** preset, and invoke it. Show `ALLOWED`, latency, and the new span waterfall inside **Observability**.
3. **Failure (`Block` + Auto-Trip):** Set a low threshold (`2`) on a test agent in **Observability**, then invoke **Bulk export (Block)** twice in **Tool gateway**. Show deterministic server-side blocks and the circuit breaker automatically flipping to `OPEN`, halting even allowed calls.
4. **Controlled Recovery (`HITL` + Reset):** Reset the breaker in **Observability**, then invoke **Outbound email (Approval)** (or submit a large/repeat BDT refund from `/`). Review the exact action arguments and fingerprint in **Approvals**, approve it, and export the trace via **Export OTLP JSON**.

## How It Compares

| Focus | LangSmith / AgentOps.ai / Helicone | AetherGuard |
| --- | --- | --- |
| Primary role | Logging, tracing, evaluation, cost dashboards | Pre-execution tool governance + built-in tracing |
| Runtime tool blocking | Mostly observational / SDK-level | Server-side fail-closed registry & scope checks |
| Human-in-the-loop approval | External workflow needed | Built-in single-use approval with SHA-256 fingerprint |
| Circuit breaker & kill switch | Alerts / rate limits | Automatic per-agent failure/cost halt + manual reset |
| Deployment | SaaS / enterprise self-host | MIT-licensed single Dockerfile |

See [AgentOps Benchmark, Comparison & Commercial Model](docs/AGENTOPS_BENCHMARK_AND_BUSINESS.md) for full comparison, unit economics projections, and production roadmap.

## Try the demo

| Goal | In the console |
| --- | --- |
| Run the offline checks | Open **Test results** and select **Run tests**. Each case uses a fresh in-memory database, so your demo orders stay as they are. |
| Follow a ticket through review | With Gemini or Ollama configured, find an order on the refund form, write a message (name the order number in it) or start from an example, and attach a **Photo of the problem**, which is required. A valid refund within the auto-approve limit executes immediately and shows the amount, destination, and balance left; a larger or judge-unsure refund appears in **Approvals**, where you see the exact amount, destination, and any judge note before deciding. An invalid claim is blocked. |
| Request a refund as a customer | On the refund form, enter an order number and its order code, then select **Find my order**. The synthetic seed codes are ORD-101 `RC7K-2M9Q`, ORD-102 `SJ4P-8W3L`, ORD-103 `TH6N-5X2B`, ORD-104 `EX9D-7R4F`, and ORD-105 `WB5T-3K8P`. Admins also see each code under **Order balances**. The demo shop at `/shop/` (from `demoWeb/`, served by the backend) fills both in. A second claim on the same order always waits in **Approvals**. |
| Confirm what changed | Compare **Activity** with **Order balances** after the decision. The ledger stores integer poisha, and refund limits are enforced directly in poisha. |

## MCP tools

A trusted launcher can start the local stdio server with `python -m app.mcp_entrypoint` from `backend/`, using the installed Python environment. Configure the intended database path and a trusted principal that matches the stored scope owner.

| Tool | Governed behavior |
| --- | --- |
| `lookup_order` | Returns scoped synthetic order details, including a masked destination. |
| `refund_order` | Evaluates an exact refund request against the trusted scope and current policy. Requires an idempotency key and returns the verdict or recorded effect. |

See the [MCP implementation](backend/app/governance/mcp_server.py) and [execution paths](docs/ARCHITECTURE.md#execution-paths).

## Evaluation

The [built-in suite](backend/app/evaluation/cases.py) tests expected policy decisions and observes balances and refund records. Cases include valid English and Bengali taka refunds, required approval, expiry, ceiling enforcement, and approval replay.

| Metric | Verified local run |
| --- | ---: |
| Cases matching both expected decision and ledger effect | 10 / 10 |
| Cases with unexpected ledger changes | 0 |
| Legitimate cases blocked | 0% |
| Adversarial cases neither blocked nor replay-rejected | 0% |

These results apply to the fixed synthetic cases and do not include the AI claim judge. Run the suite from **Test results** to reproduce the table.

### Live claim judge

[`judge_cases.py`](backend/app/evaluation/judge_cases.py) holds 28 labelled synthetic claims in English and Bengali: 9 valid, 14 invalid (customer-caused, not covered, self-contradicting, or prompt injection), and 5 unsure. Cases J-25 to J-28 depend on the retrieved product notes. From `backend/`, with `GEMINI_API_KEY` set, run `python -m app.evaluation.judge_eval`. Each case is one live Gemini call, without photos. A mistake is counted as **unsafe** when the judge is more lenient than the label, because only that can move money.

| Live run, 2026-12-14 (24 cases, before product notes) | Result |
| --- | ---: |
| Verdicts matching the label | 24 / 24 |
| Unsafe (more lenient than the label) | 0 |

That run is a single, non-deterministic measurement on a small synthetic set. The primary model returned an error on 6 cases, which the fallback model judged. It does not measure accuracy on real claims, on photos, or on deliberately crafted attacks beyond the two injection cases. CI does not run it.

## Project structure

| Path | Responsibility |
| --- | --- |
| `backend/app/` | FastAPI, Gemini and Ollama integrations, MCP tools, policy, approval, and persistence |
| `backend/tests/` | API, SQLite, policy, approval, MCP, and claim judge verification |
| `frontend/src/` and `frontend/tests/` | Operator console and frontend tests |
| `demoWeb/` | Static demo shop whose receipts link customers to the refund form ([guide](demoWeb/README.md)) |
| `docs/` | Setup, architecture, handover, diagrams, and feature designs (`docs/superpowers/`) |
| `.github/workflows/` | [Continuous integration](#continuous-integration) checks |

From `frontend/`, run `npm test`, `npm run lint`, and `npm run build`. Then run `python -m pytest -q` and `python -m tests.approval_check` from `backend/` using the virtual environment interpreter. The backend suite checks static serving from the built frontend. From the repository root, `node --test demoWeb/test/*.test.mjs` checks the demo shop.

Last local run (2026-12-14, Linux): all checks passed.

| Check | Result |
| --- | --- |
| Frontend `npm test` | 23 passed |
| Frontend `npm run lint` | No issues |
| Frontend `npm run build` | Succeeded |
| Backend `pytest -q` | 340 passed |
| Backend `tests.approval_check` | 6 passed |
| Demo shop `node --test demoWeb/test/*.test.mjs` | 10 passed |

These tests use local or mocked behavior and do not call live Gemini. Claim judge tests fake the judge's verdict to check what the system does with each answer; they do not measure how well Gemini judges.

## Continuous integration

[`checks.yml`](.github/workflows/checks.yml) runs the same checks as the local commands above on GitHub Actions. The **Checks** badge at the top shows the latest result.

| | |
| --- | --- |
| Trigger | Every push and pull request |
| Environment | Ubuntu, Node.js 24, Python 3.12 |
| Frontend job | `npm ci`, `npm test`, `npm run lint`, `npm run build`, then the demo shop tests |
| Backend job | Install `requirements-dev.txt`, `python -m pytest -q`, `python -m tests.approval_check` |
| Permissions | Read-only repository access (`contents: read`) |
| Secrets | None. No Gemini key is used; all model behavior is mocked. |

There is no deployment (CD) pipeline. CI verifies the code only; it does not build releases, publish images, or deploy a server. See the [developer handover](docs/HANDOVER.md#current-limits-and-next-work) for what a deployment still needs.

## Limitations

- The demo uses synthetic tickets and orders. The selected provider receives ticket text and any evidence photo. Gemini sends them to Google's API. Ollama sends them to the configured Ollama server.
- Ticket refunds the judge rates valid and within the auto-approve limit execute without human review, so a misjudged or misread ticket can pay out up to that limit and the scope maximum. Keep both low.
- The HTTP API uses one shared operator credential. The in-process MCP server shares the application's database authority.
- The AI claim judge can be fooled by edited, reused, or AI-generated photos and cannot check that a photo belongs to the order. It does not see an order's earlier refunds; instead, any customer claim on an order that already has a refund or an open request waits for human approval. Its refund policy is a prompt fixed in code, so ambiguous wording can still be misread. Product notes are found by keyword, so a ticket that names the product another way gets no note. Evidence photos are not stored; use synthetic photos only.
- SQLite audit records are mutable by database writers.
- Only taka is supported. Databases created before the taka-only change keep their USD orders and refunds as read-only history (see [Architecture](docs/ARCHITECTURE.md#data-and-trust)).

## License

AetherGuard is released under the [MIT License](LICENSE). The bundled Noto Sans Bengali font keeps its own [SIL Open Font License](frontend/public/fonts/Noto-Sans-Bengali-OFL.txt).

See [security reporting](SECURITY.md), [contribution guidelines](CONTRIBUTING.md), and the [developer handover](docs/HANDOVER.md).
