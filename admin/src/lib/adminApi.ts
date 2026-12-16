import { apiFetch } from "./api";
import type {
  AdminCodDiscrepancyItem,
  AdminComplaintItem,
  CodDiscrepancyResolveBody,
  CodDiscrepancyResolveResult,
  ComplaintResolveBody,
  ComplaintResolveResult,
  FailedHandoverVerifyBody,
  FailedHandoverVerifyResult,
  GlobalSuggestion,
  ListingModerationResult,
  ListingModerationStatus,
  ModerationBody,
  OrderEscalationItem,
  PaginatedResponse,
  PendingFailedHandoverItem,
  PrepCancelResolveBody,
  PrepCancelResolveResult,
  ReviewModerationResult,
  ReviewModerationStatus,
  SuggestionDecisionBody,
  SuggestionDecisionResult,
  VerificationDecisionBody,
  VerificationDecisionResult,
  VerificationQueueItem,
  VerificationRequestDetail,
} from "../types/admin";

export interface AdminApiOptions {
  baseUrl?: string;
  fetchImpl?: typeof fetch;
  signal?: AbortSignal;
}

export const MAX_PAGE_LIMIT = 30;

export function clampLimit(limit: number | undefined): number {
  if (limit === undefined || !Number.isFinite(limit)) return MAX_PAGE_LIMIT;
  return Math.min(MAX_PAGE_LIMIT, Math.max(1, Math.trunc(limit)));
}

function buildQuery(params: Record<string, string | number | undefined>): string {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === "") continue;
    qs.set(key, String(value));
  }
  const text = qs.toString();
  return text ? `?${text}` : "";
}

function get<T>(path: string, token: string, opts: AdminApiOptions): Promise<T> {
  return apiFetch<T>(path, {
    method: "GET",
    token,
    baseUrl: opts.baseUrl,
    fetchImpl: opts.fetchImpl,
    signal: opts.signal,
  });
}

function post<T>(path: string, token: string, body: unknown, opts: AdminApiOptions): Promise<T> {
  return apiFetch<T>(path, {
    method: "POST",
    token,
    body: JSON.stringify(body),
    baseUrl: opts.baseUrl,
    fetchImpl: opts.fetchImpl,
    signal: opts.signal,
  });
}

export function listVerificationQueue(
  token: string,
  args: { status?: string; limit?: number; offset?: number } = {},
  opts: AdminApiOptions = {},
): Promise<PaginatedResponse<VerificationQueueItem>> {
  const query = buildQuery({
    status: args.status,
    limit: clampLimit(args.limit),
    offset: args.offset !== undefined ? Math.max(0, Math.trunc(args.offset)) : undefined,
  });
  return get(`/api/v1/admin/sellers/verification-queue${query}`, token, opts);
}

export function getVerificationRequest(
  token: string,
  args: { requestId: string },
  opts: AdminApiOptions = {},
): Promise<VerificationRequestDetail> {
  return get(
    `/api/v1/admin/sellers/verification-requests/${encodeURIComponent(args.requestId)}`,
    token,
    opts,
  );
}

export function decideVerification(
  token: string,
  args: { requestId: string; body: VerificationDecisionBody },
  opts: AdminApiOptions = {},
): Promise<VerificationDecisionResult> {
  return post(
    `/api/v1/admin/sellers/verification-requests/${encodeURIComponent(args.requestId)}/decision`,
    token,
    args.body,
    opts,
  );
}

export function listGlobalSuggestions(
  token: string,
  args: { status?: string; limit?: number; offset?: number } = {},
  opts: AdminApiOptions = {},
): Promise<PaginatedResponse<GlobalSuggestion>> {
  const query = buildQuery({
    status: args.status ?? "PENDING",
    limit: clampLimit(args.limit),
    offset: args.offset !== undefined ? Math.max(0, Math.trunc(args.offset)) : undefined,
  });
  return get(`/api/v1/admin/global-product-suggestions${query}`, token, opts);
}

export function decideSuggestion(
  token: string,
  args: { suggestionId: string; body: SuggestionDecisionBody },
  opts: AdminApiOptions = {},
): Promise<SuggestionDecisionResult> {
  return post(
    `/api/v1/admin/global-product-suggestions/${encodeURIComponent(args.suggestionId)}/decision`,
    token,
    args.body,
    opts,
  );
}

export function moderateListing(
  token: string,
  args: { listingId: string; body: ModerationBody<ListingModerationStatus> },
  opts: AdminApiOptions = {},
): Promise<ListingModerationResult> {
  return post(
    `/api/v1/admin/listings/${encodeURIComponent(args.listingId)}/moderate`,
    token,
    args.body,
    opts,
  );
}

export function moderateReview(
  token: string,
  args: { reviewId: string; body: ModerationBody<ReviewModerationStatus> },
  opts: AdminApiOptions = {},
): Promise<ReviewModerationResult> {
  return post(
    `/api/v1/admin/reviews/${encodeURIComponent(args.reviewId)}/moderate`,
    token,
    args.body,
    opts,
  );
}

export function listOrderEscalations(
  token: string,
  args: { limit?: number; offset?: number } = {},
  opts: AdminApiOptions = {},
): Promise<PaginatedResponse<OrderEscalationItem>> {
  const query = buildQuery({
    limit: clampLimit(args.limit),
    offset: args.offset !== undefined ? Math.max(0, Math.trunc(args.offset)) : undefined,
  });
  return get(`/api/v1/admin/orders/escalations${query}`, token, opts);
}

export function resolvePrepCancel(
  token: string,
  args: { orderId: string; body: PrepCancelResolveBody },
  opts: AdminApiOptions = {},
): Promise<PrepCancelResolveResult> {
  return post(
    `/api/v1/admin/orders/${encodeURIComponent(args.orderId)}/prep-cancel/resolve`,
    token,
    args.body,
    opts,
  );
}

export function listAdminComplaints(
  token: string,
  args: { status?: string; limit?: number; offset?: number } = {},
  opts: AdminApiOptions = {},
): Promise<PaginatedResponse<AdminComplaintItem>> {
  const query = buildQuery({
    status: args.status,
    limit: clampLimit(args.limit),
    offset: args.offset !== undefined ? Math.max(0, Math.trunc(args.offset)) : undefined,
  });
  return get(`/api/v1/admin/complaints${query}`, token, opts);
}

export function resolveComplaint(
  token: string,
  args: { complaintId: string; body: ComplaintResolveBody },
  opts: AdminApiOptions = {},
): Promise<ComplaintResolveResult> {
  return post(
    `/api/v1/admin/complaints/${encodeURIComponent(args.complaintId)}/resolve`,
    token,
    args.body,
    opts,
  );
}

export function listCodDiscrepancies(
  token: string,
  args: { status?: string; limit?: number; offset?: number } = {},
  opts: AdminApiOptions = {},
): Promise<PaginatedResponse<AdminCodDiscrepancyItem>> {
  const query = buildQuery({
    status: args.status,
    limit: clampLimit(args.limit),
    offset: args.offset !== undefined ? Math.max(0, Math.trunc(args.offset)) : undefined,
  });
  return get(`/api/v1/admin/cod-discrepancies${query}`, token, opts);
}

export function resolveCodDiscrepancy(
  token: string,
  args: { discrepancyId: string; body: CodDiscrepancyResolveBody },
  opts: AdminApiOptions = {},
): Promise<CodDiscrepancyResolveResult> {
  return post(
    `/api/v1/admin/cod-discrepancies/${encodeURIComponent(args.discrepancyId)}/resolve`,
    token,
    args.body,
    opts,
  );
}

export function listPendingFailedHandovers(
  token: string,
  args: { limit?: number; offset?: number } = {},
  opts: AdminApiOptions = {},
): Promise<PaginatedResponse<PendingFailedHandoverItem>> {
  const query = buildQuery({
    limit: clampLimit(args.limit),
    offset: args.offset !== undefined ? Math.max(0, Math.trunc(args.offset)) : undefined,
  });
  return get(`/api/v1/admin/failed-handovers/pending${query}`, token, opts);
}

export function verifyFailedHandover(
  token: string,
  args: { orderId: string; body: FailedHandoverVerifyBody },
  opts: AdminApiOptions = {},
): Promise<FailedHandoverVerifyResult> {
  return post(
    `/api/v1/admin/failed-handovers/${encodeURIComponent(args.orderId)}/verify`,
    token,
    args.body,
    opts,
  );
}
