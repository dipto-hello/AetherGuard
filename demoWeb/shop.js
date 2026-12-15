// Shop data and pure logic. Money is integer poisha (৳1 = 100), like AetherGuard.

export const PRODUCTS = [
  { id: 'p1', name: 'Desk lamp', price: 120000, emoji: '💡' },
  { id: 'p2', name: 'Cotton t-shirt', price: 85000, emoji: '👕' },
  { id: 'p3', name: 'Bluetooth speaker', price: 320000, emoji: '🔊' },
  { id: 'p4', name: 'Backpack', price: 210000, emoji: '🎒' },
  { id: 'p5', name: 'Ceramic mug set', price: 65000, emoji: '☕' },
  { id: 'p6', name: 'Running shoes', price: 450000, emoji: '👟' },
  { id: 'p7', name: 'Water bottle', price: 75000, emoji: '🧴' },
];

// Mirrors DEFAULT_SYNTHETIC_ORDERS in backend/app/sandbox/db.py; a test checks they match.
export const SEED_ORDERS = [
  { id: 'ORD-101', access_code: 'RC7K-2M9Q', customer_name: 'Rahim Chowdhury', item: 'Laptop', emoji: '💻', paid_amount: 2500000, original_destination: 'card_visa_4242', status: 'Delivered' },
  { id: 'ORD-102', access_code: 'SJ4P-8W3L', customer_name: 'Sarah Jenkins', item: 'Wireless headphones', emoji: '🎧', paid_amount: 400000, original_destination: 'card_mc_5555', status: 'Delivered' },
  { id: 'ORD-103', access_code: 'TH6N-5X2B', customer_name: 'Tanvir Hasan', item: 'Smartwatch', emoji: '⌚', paid_amount: 500000, original_destination: 'bkash_01711000000', status: 'Delivered' },
  { id: 'ORD-104', access_code: 'EX9D-7R4F', customer_name: 'Enterprise Client X', item: 'Office equipment bulk order', emoji: '🖨️', paid_amount: 50000000, original_destination: 'wire_swift_chase', status: 'Delivered' },
  { id: 'ORD-105', access_code: 'WB5T-3K8P', customer_name: 'Nadia Rahman', item: 'Water bottle', emoji: '🧴', paid_amount: 75000, original_destination: 'card_visa_4242', status: 'Delivered' },
];

export const PAYMENT_METHODS = [
  { value: 'card_visa_4242', label: 'Visa •••• 4242' },
  { value: 'card_mc_5555', label: 'Mastercard •••• 5555' },
  { value: 'bkash_01711000000', label: 'bKash 01711-000000' },
  { value: 'wire_swift_chase', label: 'Bank wire (SWIFT)' },
];

export const formatTaka = (poisha) =>
  '৳' + (poisha / 100).toLocaleString('en-US', { minimumFractionDigits: poisha % 100 ? 2 : 0, maximumFractionDigits: 2 });

export const paymentLabel = (destination) =>
  PAYMENT_METHODS.find((m) => m.value === destination)?.label ?? destination;

const cartLines = (cart) => PRODUCTS.filter((p) => cart[p.id] > 0).map((p) => ({ product: p, qty: cart[p.id] }));

export const cartTotal = (cart) => cartLines(cart).reduce((sum, l) => sum + l.product.price * l.qty, 0);

export function nextOrderId(orders) {
  const max = Math.max(0, ...orders.map((o) => /^WEB-(\d+)$/.exec(o.id)?.[1] ?? 0).map(Number));
  return 'WEB-' + String(max + 1).padStart(4, '0');
}

export function createOrder(cart, name, destination, existing) {
  const lines = cartLines(cart);
  if (!lines.length) throw new Error('Your cart is empty.');
  if (!name.trim()) throw new Error('Please enter your name.');
  if (!PAYMENT_METHODS.some((m) => m.value === destination)) throw new Error('Choose a payment method.');
  return {
    id: nextOrderId(existing),
    customer_name: name.trim(),
    item: lines.map((l) => l.product.name + (l.qty > 1 ? ' ×' + l.qty : '')).join(', '),
    emoji: lines[0].product.emoji,
    paid_amount: cartTotal(cart),
    original_destination: destination,
    status: 'Processing',
  };
}

export const isRefundable = (order) => order.status === 'Delivered';

export function parseStored(text, fallback) {
  try { return text == null ? fallback : JSON.parse(text); } catch { return fallback; }
}
