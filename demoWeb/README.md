# Dokan Demo: a shop that hands refunds to AetherGuard

A static demo storefront. Shoppers browse, add to cart and place orders. On **My orders**, the five delivered orders (ORD-101 to ORD-105) have a **Request refund** button that opens the AetherGuard user panel in a new tab, where the refund is decided. All data is synthetic.

## Run it

The AetherGuard backend serves the shop at `/shop/`: on Render that is `https://<your-site>/shop/`, and locally `http://127.0.0.1:8000/shop/`. There, **Request refund** opens the refund form on the same site. To run the shop on its own instead:

1. Start AetherGuard as described in [docs/SETUP.md](../docs/SETUP.md), with `AETHERGUARD_PUBLIC_REFUNDS=true` in `backend/.env` so shoppers need no password. On port 5500 the shop links to the panel at `http://localhost:5173`; on any other port it links to its own site. To change that, edit `AETHERGUARD_URL` at the top of `app.js`.
2. From the repository root, serve the shop:

   ```bash
   python3 -m http.server 5500 -d demoWeb
   ```

3. Open `http://localhost:5500`, go to **My orders**, click **Request refund**. AetherGuard opens with that order and its receipt code filled in, so it finds the order straight away. Admins sign in at `http://localhost:5173/#admin`.

## Notes

- Only ORD-101 to ORD-105 can be refunded, because they are the orders AetherGuard knows. Orders placed in the shop are kept in the browser (`localStorage`) and show "Refunds open after delivery". Each seed order shows its synthetic **Order code**, which AetherGuard needs before it will look up or refund the order.
- **My orders** marks completed refunds as **Refunded** or **Partially refunded** and refreshes when you return to the page. Fully refunded orders stay listed without a refund button. The admin sandbox reset restores the balances.
- The shop keeps its own copy of the seed orders in `shop.js`. A test checks it against `backend/app/sandbox/db.py`.

## Test

```bash
node --test demoWeb/test/*.test.mjs
```
