import assert from 'node:assert/strict';
import test from 'node:test';
import {
  formatCostUsd,
  formatLatencyMs,
  spanWidthPercent,
  formatPendingActionHeadline,
} from '../src/observabilityHelpers.ts';

test('formatCostUsd formats integer micro-USD accurately', () => {
  assert.equal(formatCostUsd(0), '$0.0000');
  assert.equal(formatCostUsd(1250), '$0.0013');
  assert.equal(formatCostUsd(5_000_000), '$5.00');
  assert.equal(formatCostUsd(-10), '$0.0000');
});

test('formatLatencyMs formats sub-millisecond, ms, and second durations', () => {
  assert.equal(formatLatencyMs(0.4), '<1 ms');
  assert.equal(formatLatencyMs(42.6), '43 ms');
  assert.equal(formatLatencyMs(1520), '1.52 s');
});

test('spanWidthPercent clamps waterfall bar width safely', () => {
  assert.equal(spanWidthPercent(0, 0), 4);
  assert.equal(spanWidthPercent(5, 100), 5);
  assert.equal(spanWidthPercent(1, 100), 4);
  assert.equal(spanWidthPercent(200, 100), 100);
});

test('formatPendingActionHeadline handles refund_order and general tools', () => {
  assert.equal(
    formatPendingActionHeadline({
      tool: 'refund_order',
      arguments: { order_id: 'ORD-101', amount: 2500000, currency: 'BDT' },
    }),
    '৳25,000.00 refund for ORD-101',
  );
  assert.equal(
    formatPendingActionHeadline({
      tool: 'send_customer_email',
      arguments: { to: 'customer@example.com', subject: 'Update' },
    }),
    'send_customer_email · customer@example.com',
  );
  assert.equal(
    formatPendingActionHeadline({
      tool: 'issue_store_credit',
      arguments: {},
    }),
    'issue_store_credit action',
  );
});
