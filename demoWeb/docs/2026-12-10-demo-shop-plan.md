# Demo Shop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A static demo storefront in `demoWeb/` whose Refund buttons hand the shopper into AetherGuard's user refund panel for the four seed orders.

**Architecture:** Pure logic and data in one ES module (`shop.js`), tested with `node --test`. Each HTML page loads `app.js`, which wires the DOM to that logic and keeps cart and shop-placed orders in `localStorage`. No build, no dependencies.

**Tech Stack:** HTML, CSS, vanilla JS (ES modules), Node 24 built-in test runner, `python3 -m http.server`.

**Spec:** `demoWeb/docs/2026-12-10-demo-shop-design.md`

## Global Constraints

- Nothing outside `demoWeb/` is created or modified.
- No npm dependencies, no build step.
- Money is held in integer poisha (1 ৳ = 100 poisha), like AetherGuard; displayed as `৳25,000`.
- Seed orders must match `backend/app/sandbox/db.py` `DEFAULT_SYNTHETIC_ORDERS` exactly in `id`, `customer_name`, `paid_amount`, `original_destination`.
- AetherGuard panel URL: `const AETHERGUARD_URL = 'http://localhost:5173';` at the top of `app.js`.
- Data is synthetic. No commits unless the user asks.

## Review Focus

1. Place order with an empty cart or blank name: must be refused with a visible message, no order created. (Task 1 test `createOrder rejects…`)
2. Corrupt or missing `localStorage` JSON: pages still render seed orders and an empty cart. (Task 1 test `parseStored falls back…`)
3. Popup blockers: Refund must be a real `<a target="_blank" rel="noopener">` link, not `window.open`, so it is never blocked. (Task 3 manual check)
4. Clipboard unavailable: the order id is still shown in the hint text, so copy failure loses nothing. (Task 3 manual check)
5. Shop-placed orders must never get a Refund link. (Task 1 test `isRefundable…`)

---

### Task 1: Data and pure logic (`shop.js`)

**Files:**
- Create: `demoWeb/shop.js`
- Test: `demoWeb/test/shop.test.mjs`

**Interfaces:**
- Produces (all exported from `shop.js`):
  - `PRODUCTS: {id: string, name: string, price: number /*poisha*/, emoji: string}[]` — six items.
  - `SEED_ORDERS: {id, customer_name, item, paid_amount, original_destination, status:'Delivered'}[]` — ORD-101 Laptop/Rahim Chowdhury/2500000/card_visa_4242; ORD-102 Wireless headphones/Sarah Jenkins/400000/card_mc_5555; ORD-103 Smartwatch/Tanvir Hasan/500000/bkash_01711000000; ORD-104 Office equipment bulk order/Enterprise Client X/50000000/wire_swift_chase.
  - `PAYMENT_METHODS: {value: string, label: string}[]` — the four destinations above with labels `Visa •••• 4242`, `Mastercard •••• 5555`, `bKash 01711-000000`, `Bank wire (SWIFT)`.
  - `formatTaka(poisha: number) -> string` — `2500000 -> '৳25,000'`, `120050 -> '৳1,200.50'`.
  - `paymentLabel(destination: string) -> string` — label from `PAYMENT_METHODS`, else the raw value.
  - `cartTotal(cart: {[productId]: qty}) -> number` — poisha; unknown ids ignored.
  - `nextOrderId(orders: {id}[]) -> string` — `WEB-0001`, then max existing WEB number + 1.
  - `createOrder(cart, name: string, destination: string, existing: {id}[]) -> {id, customer_name, item, paid_amount, original_destination, status:'Processing'}` — throws `Error('Your cart is empty.')` / `Error('Please enter your name.')` / `Error('Choose a payment method.')`. `item` is product names joined with `, ` (with `×qty` when qty > 1).
  - `isRefundable(order) -> boolean` — true only for `status === 'Delivered'`.
  - `parseStored(text: string|null, fallback) -> any` — `JSON.parse`, returns `fallback` on null or parse error.

- [ ] **Step 1: Write the failing tests** in `demoWeb/test/shop.test.mjs` using `node:test` and `node:assert/strict`:
  - `formatTaka` cases above.
  - `cartTotal({p1:2, nope:1})` equals `2 * PRODUCTS[0].price` (p1 = first product id).
  - `nextOrderId([])==='WEB-0001'`, `nextOrderId([{id:'WEB-0009'},{id:'ORD-104'}])==='WEB-0010'`.
  - `createOrder rejects` empty cart, blank/whitespace name, unknown destination (assert.throws with the messages above).
  - `createOrder` happy path: id `WEB-0001`, status `Processing`, `paid_amount === cartTotal(cart)`, name trimmed.
  - `isRefundable`: every `SEED_ORDERS` entry true; a created order false.
  - `parseStored falls back` on `null` and `'{bad'`; parses `'[1]'`.
  - `seed orders match AetherGuard`: read `../../backend/app/sandbox/db.py` (relative to the test file via `import.meta.url`), for each seed order assert the file contains `"id": "<id>"`, `"customer_name": "<name>"`, `"paid_amount": <amount>`, `"original_destination": "<dest>"`. Read-only.

- [ ] **Step 2: Run** `node --test demoWeb/test/` — Expected: FAIL (cannot find module `../shop.js`).

- [ ] **Step 3: Implement `demoWeb/shop.js`** to the interfaces above. `formatTaka` uses `Intl.NumberFormat('en-US', {maximumFractionDigits: 2})` on `poisha/100`, prefixed `৳`.

- [ ] **Step 4: Run** `node --test demoWeb/test/` — Expected: all tests pass.

### Task 2: Shop and cart pages

**Files:**
- Create: `demoWeb/index.html`, `demoWeb/cart.html`, `demoWeb/style.css`, `demoWeb/app.js`

**Interfaces:**
- Consumes: Task 1 exports.
- Produces in `app.js`: `localStorage` keys `demoShopCart` (`{[productId]: qty}`) and `demoShopOrders` (array of created orders). Each page has `<body data-page="shop|cart|orders">`; `app.js` (`<script type="module">`) dispatches on it.

- [ ] **Step 1: Build pages.** Shared header (store name "Dokan Demo", nav: Shop, Cart (count), My orders) and a footer line "Demo store with synthetic data. Refunds are reviewed by AetherGuard." Shop: product grid with name, emoji, price, "Add to cart". Cart: line items with − / + / remove, total, checkout form (name input, payment `<select>` from `PAYMENT_METHODS`, "Place order"). On submit call `createOrder`; on error show message in a `role="alert"` element; on success save order, clear cart, go to `orders.html`. Light, clean CSS; labels on all inputs; visible focus.
- [ ] **Step 2: Verify** — serve with `python3 -m http.server 5500 -d demoWeb` and fetch `/`, `/cart.html`, `/app.js`, `/shop.js`: all HTTP 200. Re-run `node --test demoWeb/test/`: pass.

### Task 3: My orders page and the AetherGuard hand-off

**Files:**
- Create: `demoWeb/orders.html`
- Modify: `demoWeb/app.js` (orders page rendering)

**Interfaces:**
- Consumes: `SEED_ORDERS`, `isRefundable`, `formatTaka`, `paymentLabel`, `parseStored`, key `demoShopOrders`, `AETHERGUARD_URL`.

- [ ] **Step 1: Build the orders page.** List shop-placed orders (newest first) then `SEED_ORDERS`. Each card: id, item, customer, amount, payment label, status badge. Refundable orders get `<a class="button" href={AETHERGUARD_URL} target="_blank" rel="noopener">Request refund</a>`; on click, `navigator.clipboard?.writeText(id).catch(()=>{})` and show a hint under that card: "AetherGuard opened in a new tab. Sign in with your customer password, choose order **{id}**, and describe the problem." Non-refundable orders show "Refunds open after delivery." A short intro panel above explains the same three steps.
- [ ] **Step 2: Verify** — `/orders.html` returns 200; `node --test demoWeb/test/` passes.

### Task 4: README

**Files:**
- Create: `demoWeb/README.md`

- [ ] **Step 1:** Write how to run: start AetherGuard as in `docs/SETUP.md` with `AETHERGUARD_USER_TOKEN` set, then `python3 -m http.server 5500 -d demoWeb`, open `http://localhost:5500`, and `node --test demoWeb/test/` to test. Note: refunds only exist for ORD-101..104; resetting AetherGuard's sandbox restores balances.
- [ ] **Step 2: Verify** — `git status --porcelain` shows only `demoWeb/` paths.
