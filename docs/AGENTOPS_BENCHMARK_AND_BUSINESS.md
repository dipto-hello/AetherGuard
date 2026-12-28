# AgentOps Benchmark, Comparison & Commercial Model

This document separates **what AetherGuard implements and measures today** from **projected commercial assumptions**. It contains no fabricated customer accounts, revenue, or compliance claims.

## 1. Competitor Comparison (Runtime Governance vs Observability)

| Capability | LangSmith | AgentOps.ai | Helicone | AWS Bedrock AgentCore / Cloudflare AI Gateway | AetherGuard (This Repo) |
| --- | --- | --- | --- | --- | --- |
| Primary focus | LLM debugging, evals & tracing | Agent session tracking | LLM proxy logging & cost | Cloud-managed gateway & routing | Pre-execution tool governance + lightweight observability |
| Blocks unsafe tool calls before state changes | No (observes) | Partial / SDK hooks | Prompt/rate limits only | Policy/IAM at cloud layer | Yes (deterministic server-side registry & scope boundary) |
| Exact-action human approval with SHA-256 fingerprint | No | No | No | Workflow integration required | Built-in (`pending_actions` + atomic anti-replay approval) |
| Pluggable tool policy registry (`allow` / `approval_required` / `block`) | No | No | No | Cloud IAM / custom rules | Built-in (`/api/agentops/tools` + live simulator) |
| Automated agent circuit breaker & kill switch | No | Alerts / budgets | Rate limits | Cloud quotas | Built-in (`circuit_breakers` + hourly cost cap + manual trip/reset) |
| OTLP/JSON trace export | OTel compatible | OTel compatible | OTel compatible | Native cloud telemetry | Built-in (`GET /api/agentops/traces/export/otlp`) |
| Self-hosted, single-container deploy | Enterprise plan | Enterprise plan | Open source | Cloud lock-in | Open source (MIT), single Dockerfile |

Note: Commercial platforms above have far deeper distributed scale, SSO, and multi-region SLAs than this prototype. AetherGuard focuses specifically on closing the gap between **logging what an agent did** and **controlling what an agent is allowed to execute**.

## 2. Measured Baseline vs Prototype Guarantees

All numbers below are reproducible locally from this repository on synthetic data.

| Metric | Verified Result | Measurement Scope |
| --- | --- | --- |
| Deterministic governance matrix | 10 / 10 passed, 0 unexpected ledger writes | `backend/app/evaluation/cases.py` (in-memory SQLite) |
| Concurrent repeat-claim race test | 1 auto-executed, 1 held for approval | `test_concurrent_user_claims_enforce_repeat_claim_review_atomically` |
| Circuit breaker auto-trip & recovery | Trips at configured threshold, blocks allowed tools, recovers on reset | `test_circuit_breaker_auto_trips_and_recovers_on_reset` |
| Non-PII trace isolation | 0 raw ticket secrets persisted in `agent_traces`, `trace_spans`, `audit_events`, or `pending_actions` | Automated canary tests |
| Live claim judge (2026-12-14 snapshot) | 24 / 24 labelled text cases, 0 unsafe lenient errors | Single non-deterministic Gemini run, pre-product-notes |

## 3. Target Buyers & Commercial Model (All Financial Figures Are `Projection`)

**Status:** Pre-revenue prototype. Zero paying customers today.

### Target Buyer Segments
1. **E-commerce & Fintech Support Teams (Bangladesh / South Asia first):** Teams automating refunds, order edits, and outbound emails over bKash/card workflows who cannot risk direct write access from LLMs.
2. **B2B AI Platform Teams:** Engineering teams connecting MCP tools (CRMs, billing, internal APIs) that need pre-execution policy gates, human approvals, and OTLP traces without building governance from scratch.

### Tiered Pricing Hypothesis (`Projection`)

| Tier | Target | Monthly Price (`Projection`) | Included Governed Tool Calls |
| --- | --- | --- | --- |
| Developer (Open Source) | Individual builders & pilots | $0 | Self-hosted, unlimited local |
| Team SaaS | Growing AI product teams | $199 / mo (`Projection`) | 100,000 calls/mo (+$0.80 per 1,000 extra) |
| Enterprise VPC | Banks, fintechs, regulated ops | $2,500 / mo (`Projection`) | Custom VPC, SSO/OIDC, SLA, append-only audit sink |

### Unit Economics Hypothesis (`Projection`)
- **Estimated cost to serve per 1,000 governed tool calls (`Projection`):** ~$0.08 to $0.18 (managed Postgres writes, OTLP ingestion, proxy compute). Note: customers pay their own LLM API bill or route through Ollama/BYOK.
- **Implied gross margin at Team overage rate ($0.80 / 1,000 calls) (`Projection`):** ~77% to 90% before support and sales overhead.
- **Illustrative scale scenario (`Projection`, not forecast):** Reaching $100M ARR at a blended $30,000/year enterprise-plus-team contract value would require roughly 3,334 paying organizations globally, which requires enterprise compliance (SOC 2 Type II, ISO 27001), dedicated cloud SRE, and channel partnerships far beyond the current MVP.

### Customer Validation Plan (Next Milestone)
Because this is a pre-revenue prototype, the immediate validation step before scaling engineering is running 5 structured discovery interviews with engineering leads who already deploy customer-facing AI agents, measuring:
1. Which tool calls they currently refuse to automate due to liability.
2. How much human review latency is acceptable for medium-risk actions.
3. Whether they prefer self-hosted VPC deployment over SaaS.

## 4. Honest Production Readiness Roadmap

| Area | Implemented Today (This Repo) | Required for Production Enterprise |
| --- | --- | --- |
| Data & Ledger | SQLite with WAL, foreign keys, integer poisha | Managed Postgres with HA backups and PITR |
| Audit Integrity | Atomic SQLite `audit_events` + SHA-256 action fingerprints | Append-only WORM storage (e.g., S3 Object Lock) with signed hash chain |
| Identity & Access | Shared admin/user bearer tokens + default-deny route allowlist | Per-user SSO/OIDC, MFA, scoped API keys, separate reviewer identities |
| Observability | Local `agent_traces`/`trace_spans`, p50/p95 metrics, OTLP/JSON export | Continuous push exporter to Grafana Tempo / Honeycomb / Datadog |
| Tool Execution | In-process MCP + stdio MCP + registry simulator | Sandboxed outbound tool workers with mTLS and secret vaulting |
| Payments & Compliance | Synthetic BDT ledger (no real payment rails) | Licensed payment gateway integration + formal security audit / PCI scope review |
