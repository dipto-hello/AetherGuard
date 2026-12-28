# Security

AetherGuard is a synthetic refund prototype. Keep access limited to trusted collaborators and run the development services on loopback.

- `AETHERGUARD_OPERATOR_TOKEN` grants admin access to protected HTTP API routes (including policy changes, approval decisions, and sandbox reset). Optional `AETHERGUARD_USER_TOKEN` (and opt-in `AETHERGUARD_PUBLIC_REFUNDS=true` for visitors without a password) grants the restricted refund-only user role, which can only call allowlisted routes and receives masked refund destinations from `/api/governance/actions/lookup`. `/api/health` and `/shop/refund-status` (synthetic seed statuses only) are unauthenticated. Reviewer and operator labels are not independent authenticated user identities.
- The stdio launcher supplies the MCP principal. The in-process MCP path shares application and database privileges. Use trusted launchers and restrict database access.
- Scoped authorization, current policy checks, exact-action fingerprints, atomic refund state updates, and idempotency reduce unintended or repeated execution. SQLite audit data is mutable by database writers.
- Use only synthetic ticket data. Live proposals send ticket text to Gemini.

Report vulnerabilities privately to the repository owner with affected revision, impact, and relevant evidence. Keep real tokens and private records out of issues and pull requests. Rotate an exposed credential promptly and remove it from publication scope, including prior Git objects.
