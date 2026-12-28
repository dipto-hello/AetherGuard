import {
  PRODUCTS, SEED_ORDERS, PAYMENT_METHODS, formatTaka, paymentLabel, cartTotal,
  createOrder, isRefundable, parseStored,
} from './shop.js';

// Served by AetherGuard itself (Render, or the backend at /shop/): same site. Run alone on :5500: the Vite dev server.
const AETHERGUARD_URL = location.port === '5500' ? 'http://localhost:5173' : location.origin;

const load = (key, fallback) => {
  try { return parseStored(localStorage.getItem(key), fallback); } catch { return fallback; }
};
const save = (key, value) => {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* storage unavailable: state lasts this page only */ }
};
const getCart = () => { const c = load('demoShopCart', {}); return c && typeof c === 'object' && !Array.isArray(c) ? c : {}; };
const getOrders = () => { const o = load('demoShopOrders', []); return Array.isArray(o) ? o : []; };

const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};

function updateCartCount() {
  const count = Object.values(getCart()).reduce((a, b) => a + b, 0);
  document.querySelector('#cart-count').textContent = count ? `(${count})` : '';
}

function setCart(cart) {
  for (const id in cart) if (!(cart[id] > 0)) delete cart[id];
  save('demoShopCart', cart);
  updateCartCount();
}

function renderShop() {
  const grid = document.querySelector('#products');
  for (const p of PRODUCTS) {
    const status = el('p', { className: 'added', role: 'status' });
    const add = el('button', { className: 'button', type: 'button', textContent: 'Add to cart' });
    add.addEventListener('click', () => {
      const cart = getCart();
      setCart({ ...cart, [p.id]: (cart[p.id] || 0) + 1 });
      status.textContent = 'Added to cart';
    });
    grid.append(el('article', { className: 'card product' },
      el('div', { className: 'emoji', ariaHidden: 'true', textContent: p.emoji }),
      el('h2', { textContent: p.name }),
      el('p', { className: 'price', textContent: formatTaka(p.price) }),
      add, status));
  }
}

function renderCart() {
  const list = document.querySelector('#cart-lines');
  const total = document.querySelector('#cart-total');
  const draw = () => {
    const cart = getCart();
    list.replaceChildren();
    const lines = PRODUCTS.filter((p) => cart[p.id] > 0);
    if (!lines.length) list.append(el('p', { className: 'muted', textContent: 'Your cart is empty. ' }, el('a', { href: 'index.html', textContent: 'Browse the shop' })));
    for (const p of lines) {
      const change = (delta) => { setCart({ ...cart, [p.id]: cart[p.id] + delta }); draw(); };
      const minus = el('button', { type: 'button', className: 'qty', textContent: '−', ariaLabel: `One less ${p.name}` });
      const plus = el('button', { type: 'button', className: 'qty', textContent: '+', ariaLabel: `One more ${p.name}` });
      const remove = el('button', { type: 'button', className: 'link', textContent: 'Remove', ariaLabel: `Remove ${p.name}` });
      minus.onclick = () => change(-1);
      plus.onclick = () => change(1);
      remove.onclick = () => change(-cart[p.id]);
      list.append(el('div', { className: 'line' },
        el('span', { textContent: `${p.emoji} ${p.name}` }),
        el('span', { className: 'qtybox' }, minus, el('span', { textContent: String(cart[p.id]) }), plus),
        el('span', { textContent: formatTaka(p.price * cart[p.id]) }),
        remove));
    }
    total.textContent = formatTaka(cartTotal(cart));
  };
  draw();

  const select = document.querySelector('#payment');
  for (const m of PAYMENT_METHODS) select.append(el('option', { value: m.value, textContent: m.label }));
  const error = document.querySelector('#checkout-error');
  document.querySelector('#checkout').addEventListener('submit', (event) => {
    event.preventDefault();
    const orders = getOrders();
    try {
      const order = createOrder(getCart(), document.querySelector('#name').value, select.value, orders);
      save('demoShopOrders', [order, ...orders]);
      setCart({});
      location.href = 'orders.html';
    } catch (err) {
      error.textContent = err.message;
    }
  });
}

function renderOrders() {
  const list = document.querySelector('#orders');
  const refundViews = [];
  for (const o of [...getOrders(), ...SEED_ORDERS]) {
    const hint = el('p', { className: 'hint', role: 'status' });
    const badge = el('span', { className: `badge ${isRefundable(o) ? 'ok' : 'wait'}`, textContent: o.status });
    let action;
    // Only seed orders exist in AetherGuard, so only they have a receipt code to send.
    if (isRefundable(o) && o.access_code) {
      action = el('a', { className: 'button', href: `${AETHERGUARD_URL}/?${new URLSearchParams({ order: o.id, code: o.access_code, item: o.item, pic: o.emoji ?? '' })}`, target: '_blank', rel: 'noopener', textContent: 'Request refund' });
      action.addEventListener('click', () => {
        hint.replaceChildren('AetherGuard opened in a new tab with order ',
          el('strong', { textContent: o.id }), ' selected. Tell us what went wrong.');
      });
    } else {
      action = el('p', { className: 'muted', textContent: isRefundable(o) ? 'This demo order is not in AetherGuard.' : 'Refunds open after delivery.' });
    }
    if (SEED_ORDERS.includes(o)) refundViews.push({ order: o, badge, action, hint });
    list.append(el('article', { className: 'card order' },
      el('div', { className: 'order-head' },
        el('h2', { textContent: o.id }),
        badge),
      el('p', { className: 'item', textContent: o.item }),
      el('dl', {},
        el('dt', { textContent: 'Customer' }), el('dd', { textContent: o.customer_name }),
        el('dt', { textContent: 'Paid' }), el('dd', { textContent: formatTaka(o.paid_amount) }),
        el('dt', { textContent: 'Payment' }), el('dd', { textContent: paymentLabel(o.original_destination) }),
        ...(o.access_code ? [el('dt', { textContent: 'Order code' }), el('dd', { textContent: o.access_code })] : [])),
      action, hint));
  }

  let pending;
  async function refreshRefundStatus() {
    pending?.abort();
    pending = new AbortController();
    try {
      const response = await fetch(`${AETHERGUARD_URL}/shop/refund-status`, { signal: pending.signal });
      if (!response.ok) return;
      const statuses = await response.json();
      for (const { order, badge, action, hint } of refundViews) {
        const status = statuses[order.id];
        badge.textContent = status === 'fully_refunded' ? 'Refunded'
          : status === 'partially_refunded' ? 'Partially refunded' : order.status;
        action.hidden = status === 'fully_refunded';
        hint.hidden = action.hidden;
      }
    } catch {
      // Keep the last known status if the shop cannot reach AetherGuard.
    }
  }
  void refreshRefundStatus();
  window.addEventListener('focus', refreshRefundStatus);
}

function renderFooterLinks() {
  const footer = document.querySelector('footer');
  if (!footer) return;
  footer.append(
    ' · ',
    el('a', { href: `${AETHERGUARD_URL}/`, target: '_blank', rel: 'noopener', textContent: 'Refund desk' }),
    ' · ',
    el('a', { href: `${AETHERGUARD_URL}/#admin`, target: '_blank', rel: 'noopener', textContent: 'Admin console' }),
  );
}

updateCartCount();
renderFooterLinks();
({ shop: renderShop, cart: renderCart, orders: renderOrders })[document.body.dataset.page]?.();
