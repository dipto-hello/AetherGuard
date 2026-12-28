import assert from 'node:assert/strict';
import test from 'node:test';
import { ApiError } from '../src/api.ts';
import { formatTicketWithOrder, isDefiniteRejection } from '../src/agentHelpers.ts';

test('isDefiniteRejection clears lock for pre-execution HTTP errors only', () => {
  for (const status of [400, 403, 404, 413, 422, 429]) {
    assert.equal(isDefiniteRejection(new ApiError('bad request', status)), true, `HTTP ${status}`);
  }
  for (const status of [409, 500, 502, 503]) {
    assert.equal(isDefiniteRejection(new ApiError('uncertain', status)), false, `HTTP ${status}`);
  }
  assert.equal(isDefiniteRejection(new Error('Network down')), false);
  assert.equal(isDefiniteRejection(new Error('Add a photo of the problem so we can check your claim.')), true);
});

test('formatTicketWithOrder prepends order ID only when missing', () => {
  assert.equal(
    formatTicketWithOrder('ORD-101', 'The item arrived damaged. Refund ৳400.'),
    'My order ORD-101: The item arrived damaged. Refund ৳400.',
  );
  assert.equal(
    formatTicketWithOrder('ORD-101', 'Please refund ৳4000.00 for order ORD-101 to card_visa_4242.'),
    'Please refund ৳4000.00 for order ORD-101 to card_visa_4242.',
  );
  assert.equal(
    formatTicketWithOrder('ORD-101', 'My ord-101 arrived broken.'),
    'My ord-101 arrived broken.',
  );
  assert.equal(
    formatTicketWithOrder('ORD-10', 'Order ORD-101 arrived broken.'),
    'My order ORD-10: Order ORD-101 arrived broken.',
  );
  assert.equal(
    formatTicketWithOrder(null, 'No order yet.'),
    'No order yet.',
  );
});
