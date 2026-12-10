# Public Refund Panel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Shoppers from the demo shop reach AetherGuard's refund form with no password and their order chosen; only staff sign in.

**Architecture:** One opt-in branch in the ASGI auth middleware grants the existing `user` role to requests with no Authorization header. The panel probes `/api/me` without a token on load and skips the password page when it gets `user`. A pure helper reads `?order=` for the form.

**Tech Stack:** FastAPI/ASGI middleware (Python 3.12, unittest via pytest), React + TypeScript (Vite), Node test runner, static `demoWeb/`.

**Spec:** `docs/superpowers/specs/2026-12-10-public-refund-panel-design.md`

## Global Constraints

- Setting `AETHERGUARD_PUBLIC_REFUNDS`: enabled only when the value is exactly `true`.
- No header + setting on → role `user` (existing `USER_ROUTES` only). Wrong password → 401 always. Admin token unset → 503 always.
- The `?order=` value only preselects; the server still derives amount and destination from its record.
- Copy: password page heading "Staff sign in"; customer header link "Staff sign in"; back link "Back to refunds"; hint keeps only "Admin password: admin".
- Disposable test state only; no commits unless the user asks.

## Review Focus

1. Header `Authorization: ` present but empty/garbage with setting on → still 401, not user. (Task 1 test)
2. Two Authorization headers with setting on → 401. (Task 1 test)
3. Panel when the server is down on load → password page with the existing "Could not reach the server" path, no crash. (Task 2 manual check)
4. `?order=` naming a fully refunded or non-BDT order, or junk like `?order=<script>` → nothing chosen. (Task 2 test)
5. Admin signs out with setting on → lands on refund form, admin data cleared. (Task 2 browser check)

---

### Task 1: Auth middleware opt-in

**Files:**
- Modify: `backend/app/auth.py` (role resolution in `OperatorAuthMiddleware.__call__`)
- Test: `backend/tests/test_auth_unit.py`
- Modify: `backend/.env.example`, `docs/SETUP.md` (configuration table), `render.yaml`

**Interfaces:**
- Produces: `GET /api/me` with no header returns `200 {"role": "user"}` when `AETHERGUARD_PUBLIC_REFUNDS=true`, else 401.

- [ ] **Step 1: Write failing test** `test_public_refunds_grants_user_role_without_header` in `AuthMiddlewareTests` (same request helper style as `test_user_token_limited_to_refund_testing_routes`, allowing no header / custom header list). With env `{OPERATOR: admin-t, USER: user-t, AETHERGUARD_PUBLIC_REFUNDS: "true"}`: no header `GET /api/me` → `(200, b'{"role": "user"}')`; no header `POST /api/agent/process-ticket` → 200; no header `GET /api/governance/pending` → 403; header `Bearer wrong` → 401; header `` (empty value) → 401; two Authorization headers → 401; `Bearer admin-t` `/api/me` → admin. With the setting `"TRUE"` or absent: no header `/api/me` → 401. With setting `true` but no operator token → 503.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_auth_unit.py` from `backend/` — Expected: new test FAILS (401 where 200 expected).
- [ ] **Step 3: Implement** in `auth.py`: after the existing header match, `elif not headers and os.environ.get("AETHERGUARD_PUBLIC_REFUNDS") == "true": role = "user"`. Keep the 503 check first.
- [ ] **Step 4: Run** the full backend suite `.venv/bin/python -m pytest -q` — Expected: all pass. (Install `requirements-dev.txt` into `.venv` first if pytest is missing.)
- [ ] **Step 5: Config/docs.** `.env.example`: commented line `# AETHERGUARD_PUBLIC_REFUNDS=true  # let visitors without a password request refunds`. `render.yaml`: env var `AETHERGUARD_PUBLIC_REFUNDS` value `"true"`. `docs/SETUP.md` config table row: "Optional. When exactly `true`, requests with no password get the user role (refund routes only). A wrong password is still refused. Off by default."

### Task 2: Panel opens without a password, staff link, order preselect

**Files:**
- Create: `frontend/src/orderLink.ts`; Test: `frontend/tests/orderLink.test.mjs`
- Modify: `frontend/src/App.tsx`, `frontend/src/components/Header.tsx`, `frontend/src/components/AgentArena.tsx`

**Interfaces:**
- Consumes: Task 1's `/api/me` behavior; existing `fetchRole()`, `setOperatorToken()`.
- Produces: `orderFromLink(search: string, orders: Order[]): string | null` — the `order` query value if it equals the id of an order with `currency === 'BDT' && refundable_amount > 0`, else `null`. `Header` new optional prop `isPublic?: boolean`. `AgentArena` new optional prop `linkedOrderId?: string | null`.

- [ ] **Step 1: Write failing test** `tests/orderLink.test.mjs`: orders `[{id:'ORD-103',currency:'BDT',refundable_amount:500000}, {id:'ORD-9',currency:'BDT',refundable_amount:0}, {id:'ORD-7',currency:'USD',refundable_amount:10}]`; `orderFromLink('?order=ORD-103', o) === 'ORD-103'`; `'?order=ORD-9'`, `'?order=ORD-7'`, `'?order=nope'`, `''`, `'?order=%3Cscript%3E'` → `null`.
- [ ] **Step 2: Run** `npm test` from `frontend/` — Expected: FAIL, cannot find `../src/orderLink.ts`.
- [ ] **Step 3: Implement** `orderFromLink` with `URLSearchParams`.
- [ ] **Step 4: Run** `npm test` — Expected: pass.
- [ ] **Step 5: Wire App.tsx.** State `publicRefunds` (false). On mount, if no role: `fetchRole()` with no token; on `'user'` set `publicRefunds=true`, `setRole('user')`, `setIsLoading(true)`; on failure stay on the password page silently. Password page: heading "Staff sign in", hint shows only "Admin password: admin", and when `publicRefunds` a "Back to refunds" button that sets role `'user'` (token stays empty). `handleDisconnect`: clear token, reset `activeTab`, `setRole(publicRefunds ? 'user' : null)`, and clear admin-only state (refunds, pending, logs) so it isn't shown. Customer header "Sign out" for the public user goes to the password page (`setRole(null)`). Pass `isPublic={publicRefunds && !isAdmin}` to Header and `linkedOrderId={orderFromLink(location.search, orders)}` to AgentArena.
- [ ] **Step 6: Header.tsx.** Customer button label: `isPublic ? 'Staff sign in' : 'Sign out'`.
- [ ] **Step 7: AgentArena.tsx.** Initial `orderOverride = linkedOrderId ?? null`; initial `activeScenario = linkedOrderId ? '' : 'normal'` (empty message box).
- [ ] **Step 8: Verify** `npm test`, `npm run lint`, `npm run build` — Expected: all succeed.

### Task 3: Shop hands off with the order; local config; end-to-end check

**Files:**
- Modify: `demoWeb/app.js`, `demoWeb/orders.html`, `demoWeb/README.md`, `backend/.env` (local, git-ignored)

- [ ] **Step 1: Shop.** Refund link `href = AETHERGUARD_URL + '/?order=' + encodeURIComponent(o.id)`; drop clipboard; hint "AetherGuard opened in a new tab with order {id} selected. Tell us what went wrong." Steps in `orders.html`: (1) Click Request refund on a delivered order. (2) AetherGuard opens with your order selected. (3) Tell us what went wrong. README: no customer password needed when `AETHERGUARD_PUBLIC_REFUNDS=true`.
- [ ] **Step 2: Local config.** In `backend/.env` set `AETHERGUARD_OPERATOR_TOKEN=admin` and add `AETHERGUARD_PUBLIC_REFUNDS=true`, without printing other values. Restart the backend.
- [ ] **Step 3: Verify.** `node --test demoWeb/test/` passes. Headless browser: open `http://localhost:5173/?order=ORD-103` → refund form visible, no password field, order select value `ORD-103`, message empty; "Staff sign in" → password page; "Back to refunds" → form; sign in with `admin` → admin console; sign out → refund form. Shop orders page links point to `http://localhost:5173/?order=ORD-10x`.
