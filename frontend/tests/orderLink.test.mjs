import assert from 'node:assert/strict';
import test from 'node:test';
import { orderFromLink, productFromLink } from '../src/orderLink.ts';

test('orderFromLink reads the order and its code from a shop link', () => {
  assert.deepEqual(orderFromLink('?order=ORD-103&code=TH6N-5X2B'), { id: 'ORD-103', code: 'TH6N-5X2B' });
  assert.deepEqual(orderFromLink('?order=%20ORD-1%20&code=%20c%20'), { id: 'ORD-1', code: 'c' });
  for (const search of ['?order=ORD-103', '?code=TH6N-5X2B', '?order=&code=x', '']) {
    assert.equal(orderFromLink(search), null, search);
  }
  assert.equal(orderFromLink('?order=' + 'x'.repeat(100) + '&code=c').id.length, 64);
});

test('productFromLink reads display-only product details', () => {
  assert.deepEqual(productFromLink('?order=ORD-101&item=Laptop&pic=%F0%9F%92%BB'), { item: 'Laptop', pic: '💻' });
  assert.deepEqual(productFromLink('?item=%20Laptop%20'), { item: 'Laptop', pic: '' });
  assert.equal(productFromLink('?order=ORD-101'), null);
  assert.equal(productFromLink('?item=%20%20'), null);
  assert.equal(productFromLink('?item=' + 'x'.repeat(200)).item.length, 80);
  assert.equal(productFromLink('?item=Laptop&pic=' + 'ab'.repeat(20)).pic, '');
});
