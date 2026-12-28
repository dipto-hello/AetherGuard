import { formatMinor } from './policyMoney.ts';

export function formatCostUsd(micros: number): string {
  const safe = Number.isFinite(micros) && micros > 0 ? micros : 0;
  const dollars = safe / 1_000_000;
  if (dollars === 0) return '$0.0000';
  if (dollars < 0.01) return `$${dollars.toFixed(4)}`;
  return `$${dollars.toFixed(2)}`;
}

export function formatLatencyMs(ms: number): string {
  const safe = Number.isFinite(ms) && ms > 0 ? ms : 0;
  if (safe < 1) return '<1 ms';
  if (safe < 1000) return `${Math.round(safe)} ms`;
  return `${(safe / 1000).toFixed(2)} s`;
}

export function spanWidthPercent(spanMs: number, totalMs: number): number {
  if (!Number.isFinite(totalMs) || totalMs <= 0 || !Number.isFinite(spanMs) || spanMs <= 0) {
    return 4;
  }
  const pct = (spanMs / totalMs) * 100;
  return Math.min(100, Math.max(4, pct));
}

export function formatPendingActionHeadline(action: {
  tool: string;
  arguments?: Record<string, unknown>;
}): string {
  const args = action.arguments ?? {};
  if (action.tool === 'refund_order') {
    const rawAmount = args.amount;
    const amount = Number.isSafeInteger(rawAmount)
      ? formatMinor(BigInt(rawAmount as number), typeof args.currency === 'string' ? args.currency : 'BDT')
      : 'Unknown amount';
    const order = typeof args.order_id === 'string' && args.order_id ? args.order_id : 'Unknown';
    return `${amount} refund for ${order}`;
  }
  const target =
    (typeof args.to === 'string' && args.to) ||
    (typeof args.order_id === 'string' && args.order_id) ||
    (typeof args.ticket_id === 'string' && args.ticket_id) ||
    (typeof args.table === 'string' && args.table) ||
    '';
  return target ? `${action.tool} · ${target}` : `${action.tool} action`;
}
