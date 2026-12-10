import assert from 'node:assert/strict';
import test from 'node:test';
import { orderFromLink, productFromLink } from '../src/orderLink.ts';

const orders = [
  { id: 'ORD-103', currency: 'BDT', refundable_amount: 500000 },
  { id: 'ORD-9', currency: 'BDT', refundable_amount: 0 },
  { id: 'ORD-7', currency: 'USD', refundable_amount: 10 },
];

test('orderFromLink picks only a refundable order named in the link', () => {
  assert.equal(orderFromLink('?order=ORD-103', orders), 'ORD-103');
  for (const search of ['?order=ORD-9', '?order=ORD-7', '?order=nope', '', '?order=%3Cscript%3E']) {
    assert.equal(orderFromLink(search, orders), null, search);
  }
});

test('productFromLink reads display-only product details', () => {
  assert.deepEqual(productFromLink('?order=ORD-101&item=Laptop&pic=%F0%9F%92%BB'), { item: 'Laptop', pic: '💻' });
  assert.deepEqual(productFromLink('?item=%20Laptop%20'), { item: 'Laptop', pic: '' });
  assert.equal(productFromLink('?order=ORD-101'), null);
  assert.equal(productFromLink('?item=%20%20'), null);
  assert.equal(productFromLink('?item=' + 'x'.repeat(200)).item.length, 80);
  assert.equal(productFromLink('?item=Laptop&pic=' + 'ab'.repeat(20)).pic, '');
});
