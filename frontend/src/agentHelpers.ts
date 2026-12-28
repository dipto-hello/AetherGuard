import { ApiError } from './api.ts';

// Server rejections that happen before anything is recorded, so the request is definitely not in flight.
const DEFINITE_REJECTION_MESSAGE = /^(This order|Choose the order|Refund permission is set|We could not find an order|Add a photo)/;
const DEFINITE_REJECTION_STATUSES = new Set([400, 403, 404, 413, 422, 429]);

export function isDefiniteRejection(err: unknown): boolean {
  if (err instanceof ApiError && DEFINITE_REJECTION_STATUSES.has(err.status)) return true;
  const message = err instanceof Error ? err.message : '';
  return DEFINITE_REJECTION_MESSAGE.test(message);
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

export function formatTicketWithOrder(orderId: string | null, ticketText: string): string {
  if (!orderId) return ticketText;
  const alreadyMentioned = new RegExp(`\\b${escapeRegExp(orderId)}\\b`, 'i').test(ticketText);
  return alreadyMentioned ? ticketText : `My order ${orderId}: ${ticketText}`;
}
