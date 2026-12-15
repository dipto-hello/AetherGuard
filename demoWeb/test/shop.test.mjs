import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  PRODUCTS, SEED_ORDERS, PAYMENT_METHODS, formatTaka, paymentLabel, cartTotal,
  nextOrderId, createOrder, isRefundable, parseStored,
} from '../shop.js';

const p1 = PRODUCTS[0].id;

test('formatTaka', () => {
  assert.equal(formatTaka(2500000), '৳25,000');
  assert.equal(formatTaka(120050), '৳1,200.50');
});

test('paymentLabel', () => {
  assert.equal(paymentLabel('card_visa_4242'), 'Visa •••• 4242');
  assert.equal(paymentLabel('something_else'), 'something_else');
});

test('cartTotal ignores unknown products', () => {
  assert.equal(cartTotal({ [p1]: 2, nope: 1 }), 2 * PRODUCTS[0].price);
});

test('nextOrderId', () => {
  assert.equal(nextOrderId([]), 'WEB-0001');
  assert.equal(nextOrderId([{ id: 'WEB-0009' }, { id: 'ORD-104' }]), 'WEB-0010');
});

test('createOrder rejects bad input', () => {
  const dest = PAYMENT_METHODS[0].value;
  assert.throws(() => createOrder({}, 'Ana', dest, []), { message: 'Your cart is empty.' });
  assert.throws(() => createOrder({ nope: 1 }, 'Ana', dest, []), { message: 'Your cart is empty.' });
  assert.throws(() => createOrder({ [p1]: 1 }, '   ', dest, []), { message: 'Please enter your name.' });
  assert.throws(() => createOrder({ [p1]: 1 }, 'Ana', 'cash', []), { message: 'Choose a payment method.' });
});

test('createOrder happy path', () => {
  const cart = { [p1]: 2, [PRODUCTS[1].id]: 1 };
  const order = createOrder(cart, '  Ana  ', 'bkash_01711000000', []);
  assert.equal(order.id, 'WEB-0001');
  assert.equal(order.status, 'Processing');
  assert.equal(order.customer_name, 'Ana');
  assert.equal(order.paid_amount, cartTotal(cart));
  assert.equal(order.item, `${PRODUCTS[0].name} ×2, ${PRODUCTS[1].name}`);
});

test('isRefundable only for delivered seed orders', () => {
  for (const o of SEED_ORDERS) assert.equal(isRefundable(o), true);
  assert.equal(isRefundable(createOrder({ [p1]: 1 }, 'Ana', 'card_visa_4242', [])), false);
});

test('parseStored falls back on bad data', () => {
  assert.deepEqual(parseStored(null, []), []);
  assert.deepEqual(parseStored('{bad', {}), {});
  assert.deepEqual(parseStored('[1]', []), [1]);
});

test('seed orders match AetherGuard', () => {
  const db = readFileSync(new URL('../../backend/app/sandbox/db.py', import.meta.url), 'utf8');
  assert.equal(SEED_ORDERS.length, 5);
  for (const o of SEED_ORDERS) {
    assert.ok(db.includes(`"id": "${o.id}"`), o.id);
    assert.ok(db.includes(`"customer_name": "${o.customer_name}"`), o.customer_name);
    assert.ok(db.includes(`"paid_amount": ${o.paid_amount}`), String(o.paid_amount));
    assert.ok(db.includes(`"original_destination": "${o.original_destination}"`), o.original_destination);
    assert.ok(db.includes(`"access_code": "${o.access_code}"`), o.access_code);
  }
});

test('every order carries a picture for the AetherGuard link', () => {
  for (const o of SEED_ORDERS) assert.ok(o.emoji, o.id);
  assert.equal(createOrder({ [PRODUCTS[2].id]: 1, [p1]: 1 }, 'Ana', 'card_visa_4242', []).emoji, PRODUCTS[0].emoji);
});
