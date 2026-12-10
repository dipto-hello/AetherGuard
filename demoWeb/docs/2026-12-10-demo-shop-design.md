# Demo shop design (approved 2026-12-10)

## Intent
Showcase AetherGuard. A believable storefront hands the shopper into AetherGuard's user refund panel, where a real policy decision happens.

## Goals
- Shop page (6 synthetic products, ৳ prices, add to cart).
- Cart & checkout (name, payment method, Place order). New orders get ids like `WEB-0001`, kept in browser localStorage.
- My orders: the four AetherGuard seed orders (ORD-101..104) with their exact ids, amounts and payment destinations, status Delivered, each with a Refund button. Shop-placed orders show Processing and "Refunds open after delivery", no Refund button.
- Refund button copies the order id and opens the AetherGuard panel (`http://localhost:5173`, one constant in `app.js`) in a new tab, with a note telling the shopper to sign in with the customer password and choose that order.

## Non-goals
Accounts, real payment, refunds of shop-placed orders, any change outside `demoWeb/`.

## Anti-goals
A Refund click that ends in "order not found". Any edit to AetherGuard's backend, frontend or repo docs.

## Approaches
- **Static HTML/CSS/JS (chosen):** no build, no installs, served with `python3 -m http.server 5500`.
- React/Vite app: npm install and a second dev server for three simple pages.
- Served from AetherGuard / reading its API: changes the existing system or puts the password in a shop page.

## Calls left to the builder (made by Claude)
- Product and customer names per seed order (customers from the seed data).
- Docs live in `demoWeb/docs/`; nothing is committed unless the user asks.
- Verification: an assert-based self-test page plus a script check that seed orders match `backend/app/sandbox/db.py`.
