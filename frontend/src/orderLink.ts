// A link like ?order=ORD-103&code=TH6N-5X2B only fills the form; the server checks the code and sets amount and destination.
export function orderFromLink(search: string): { id: string; code: string } | null {
  const params = new URLSearchParams(search);
  const id = (params.get('order') ?? '').trim().slice(0, 64);
  const code = (params.get('code') ?? '').trim().slice(0, 32);
  return id && code ? { id, code } : null;
}

// Display-only product details sent by the shop; the server never sees or trusts them.
export function productFromLink(search: string): { item: string; pic: string } | null {
  const params = new URLSearchParams(search);
  const item = (params.get('item') ?? '').trim().slice(0, 80);
  const pic = (params.get('pic') ?? '').trim();
  return item ? { item, pic: pic.length <= 8 ? pic : '' } : null;
}
