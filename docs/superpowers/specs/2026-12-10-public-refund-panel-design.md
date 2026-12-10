# Public refund panel design (approved 2026-12-10)

## Intent
Shoppers coming from the demo shop (`demoWeb/`) land directly in AetherGuard's refund form with their order chosen. Only staff need a password.

## Goals
- `AETHERGUARD_PUBLIC_REFUNDS` setting, off unless exactly `true`. When on, an API request with **no** Authorization header gets the `user` role (the existing five `USER_ROUTES`). A wrong password still gets 401. Off = today's behavior. Unset admin token still fails every protected request (503).
- Panel: on load, ask `/api/me` without a password; role `user` opens the refund form directly, otherwise the password page as today.
- Customer header gets a **Staff sign in** link to the password page; that page gets **Back to refunds** (only when public refunds are on). Admin sign-out returns to the refund form when public.
- `?order=ORD-103` chooses that order in the form if it is still refundable (BDT, balance > 0); the message box starts empty. Unknown or exhausted orders are ignored.
- Shop: button opens `<panel>/?order=<id>`; steps drop "sign in with your customer password" and the clipboard copy.
- Password page titled "Staff sign in"; drops the "User password: user" hint; keeps "Admin password: admin". Local `.env` admin password set to `admin`, public refunds on locally and in `render.yaml`. Setting documented in `docs/SETUP.md`.

## Non-goals
Customer accounts; restricting a shopper to their own orders.

## Anti-goals
A wrong password silently treated as customer; admin routes reachable without the admin password; the link widening a refund (the server still derives amount and destination from its record).

## Approaches
1. **Opt-in setting, off by default (chosen):** open only where enabled; fail-closed elsewhere.
2. Always open: removes a documented protection everywhere.
3. Customer password in the shop link: password leaks into page, history, logs; direct visitors still see a password page.

## Calls made by Claude
Setting name; copy; admin password `admin` locally; tests: off → 401 without password; on → user role only, admin routes 403, wrong password 401; link order picked only when refundable. No commits unless asked.

## Revision (2026-12-10, user request)
No staff link for shoppers. Admin sign-in lives at the separate address `/#admin` (hash, so it works with the static-only production server too). Signing out there returns to the admin password page; leaving `#admin` returns to the refund form when public refunds are on. "Back to refunds" removed.
