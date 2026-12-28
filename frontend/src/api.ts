import type {
  Order,
  Refund,
  PendingAction,
  AuditEvent,
  PolicyConfig,
  BenchmarkTicket,
  AgentTrace,
  EvaluationReport
} from './types';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

let operatorToken = '';

export function setOperatorToken(token: string) {
  operatorToken = token;
}

async function extractErrorMessage(res: Response, fallback: string): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data?.detail === 'string') return data.detail;
    if (typeof data?.detail?.message === 'string') return data.detail.message;
    if (Array.isArray(data?.detail)) {
      return data.detail.map((err: any) => err.msg || JSON.stringify(err)).join(', ');
    }
    if (typeof data?.message === 'string') return data.message;
    if (typeof data?.error === 'string') return data.error;
  } catch {
    // Non-JSON response body
  }
  return res.statusText || fallback;
}

async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (operatorToken) headers.set('Authorization', `Bearer ${operatorToken}`);
  const response = await fetch(input, { ...init, headers });
  if (response.status === 401 || response.status === 403) throw new ApiError('Access denied. Check the operator token.', response.status);
  if (response.status === 503) {
    let errorDetail = '';
    try {
      const errorBody = await response.clone().json();
      errorDetail = typeof errorBody?.detail === 'string' ? errorBody.detail : '';
    } catch {
      // empty body or not JSON
    }
    if (!errorDetail || errorDetail.includes('operator') || errorDetail.includes('configured')) {
      throw new ApiError('The server is not configured for operator access.', 503);
    }
    throw new ApiError(errorDetail, 503);
  }
  return response;
}

export async function fetchDemoAdminHint(): Promise<boolean> {
  try {
    const res = await fetch('/api/health');
    if (!res.ok) return false;
    const data = await res.json();
    return Boolean(data?.demo_admin_hint);
  } catch {
    return false;
  }
}

export async function fetchRole(): Promise<'admin' | 'user'> {
  const res = await apiFetch(`/api/me`);
  if (!res.ok) throw new ApiError(await extractErrorMessage(res, 'Failed to check sign-in'), res.status);
  return (await res.json()).role;
}

export async function fetchOrders(): Promise<Order[]> {
  const res = await apiFetch(`/api/sandbox/orders`);
  if (!res.ok) throw new ApiError(await extractErrorMessage(res, 'Failed to fetch sandbox orders'), res.status);
  const data = await res.json();
  return data.orders;
}

// Customers see one order, and only with the code from their receipt.
export async function findMyOrder(orderId: string, accessCode: string): Promise<Order> {
  const res = await apiFetch(`/api/sandbox/orders/find`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ order_id: orderId, access_code: accessCode }),
  });
  if (!res.ok) throw new ApiError(await extractErrorMessage(res, 'Could not find the order.'), res.status);
  return (await res.json()).order;
}

export async function updateOrderPaidAmount(order: Order, paidAmount: number): Promise<Order> {
  const res = await apiFetch(`/api/sandbox/orders/${encodeURIComponent(order.id)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      paid_amount: paidAmount,
      expected_paid_amount: order.paid_amount,
      expected_refundable_amount: order.refundable_amount,
    }),
  });
  if (!res.ok) throw new ApiError(await extractErrorMessage(res, 'Could not update the order.'), res.status);
  return (await res.json()).order;
}

export async function fetchRefunds(): Promise<Refund[]> {
  const res = await apiFetch(`/api/sandbox/refunds`);
  if (!res.ok) throw new ApiError(await extractErrorMessage(res, 'Failed to fetch refunds'), res.status);
  const data = await res.json();
  return data.refunds;
}

export async function resetSandbox(): Promise<string> {
  const res = await apiFetch(`/api/sandbox/reset`, { method: 'POST' });
  if (!res.ok) throw new ApiError(await extractErrorMessage(res, 'Failed to reset sandbox'), res.status);
  const data = await res.json();
  return data.message;
}

export async function fetchPolicy(): Promise<PolicyConfig> {
  const res = await apiFetch(`/api/governance/policy`);
  if (!res.ok) throw new ApiError(await extractErrorMessage(res, 'Failed to fetch policy configuration'), res.status);
  const data = await res.json();
  return data.policy;
}

export async function updatePolicy(updates: Partial<PolicyConfig>): Promise<PolicyConfig> {
  const res = await apiFetch(`/api/governance/policy`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates)
  });
  if (!res.ok) throw new ApiError(await extractErrorMessage(res, 'Failed to update policy'), res.status);
  const data = await res.json();
  return data.policy;
}

export async function fetchPendingApprovals(): Promise<PendingAction[]> {
  const res = await apiFetch(`/api/governance/pending-approvals`);
  if (!res.ok) throw new ApiError(await extractErrorMessage(res, 'Failed to fetch pending approvals'), res.status);
  const data = await res.json();
  return data.pending_actions;
}

export async function decideApproval(
  actionId: string,
  decision: 'approve' | 'reject',
  reviewerId: string,
  reason?: string
): Promise<{ status: string; refund?: Refund }> {
  const res = await apiFetch(`/api/governance/approvals/${actionId}/decide`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ decision, reviewer_id: reviewerId, reason })
  });
  if (!res.ok) {
    throw new ApiError(await extractErrorMessage(res, 'Failed to submit approval decision'), res.status);
  }
  const data = await res.json();
  return data.result;
}

export async function fetchAuditLogs(): Promise<AuditEvent[]> {
  const res = await apiFetch(`/api/governance/audit-logs?limit=50`);
  if (!res.ok) throw new ApiError(await extractErrorMessage(res, 'Failed to fetch audit logs'), res.status);
  const data = await res.json();
  return data.logs;
}

export async function fetchBenchmarkTickets(): Promise<BenchmarkTicket[]> {
  const res = await apiFetch(`/api/agent/tickets`);
  if (!res.ok) throw new ApiError(await extractErrorMessage(res, 'Failed to fetch tickets'), res.status);
  const data = await res.json();
  return data.tickets;
}

export async function processAgentTicket(
  ticketText: string,
  orderId: string,
  orderCode: string,
  idempotencyKey?: string,
  expectedAmount?: number,
  evidence?: { data: string; mimeType: string },
): Promise<AgentTrace> {
  const res = await apiFetch(`/api/agent/process-ticket`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      ticket_text: ticketText,
      order_id: orderId,
      order_code: orderCode,
      expected_amount: expectedAmount,
      idempotency_key: idempotencyKey,
      evidence_image: evidence?.data,
      evidence_mime_type: evidence?.mimeType
    })
  });
  if (!res.ok) throw new ApiError(await extractErrorMessage(res, 'Failed to process ticket with agent'), res.status);
  const data = await res.json();
  return data.trace;
}

export async function runEvaluationSuite(): Promise<EvaluationReport> {
  const res = await apiFetch(`/api/evaluation/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' }
  });
  if (!res.ok) throw new ApiError(await extractErrorMessage(res, 'Failed to run evaluation suite'), res.status);
  const data = await res.json();
  return data.report;
}

export async function lookupAction(key: string): Promise<{ action_id: string; status: string; refund: Refund | null }> {
  const params = new URLSearchParams({ idempotency_key: key });
  const res = await apiFetch(`/api/governance/actions/lookup?${params}`);
  if (res.status === 404) throw new ApiError('No action is recorded yet. A request may still be in progress; do not assume it is safe to retry.', 404);
  if (!res.ok) throw new ApiError(await extractErrorMessage(res, 'Could not check the action outcome.'), res.status);
  return (await res.json()).action;
}
