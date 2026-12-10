import type { Order } from './types';

// A link like ?order=ORD-103 only preselects; the server still sets amount and destination from its record.
export function orderFromLink(search: string, orders: Pick<Order, 'id' | 'currency' | 'refundable_amount'>[]): string | null {
  const id = new URLSearchParams(search).get('order');
  return orders.some((o) => o.id === id && o.currency === 'BDT' && o.refundable_amount > 0) ? id : null;
}

// Display-only product details sent by the shop; the server never sees or trusts them.
export function productFromLink(search: string): { item: string; pic: string } | null {
  const params = new URLSearchParams(search);
  const item = (params.get('item') ?? '').trim().slice(0, 80);
  const pic = (params.get('pic') ?? '').trim();
  return item ? { item, pic: pic.length <= 8 ? pic : '' } : null;
}
