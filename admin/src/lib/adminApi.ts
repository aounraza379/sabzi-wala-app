import { apiFetch } from "./api";
import type {
  GlobalSuggestion,
  ListingModerationResult,
  ListingModerationStatus,
  ModerationBody,
  PaginatedResponse,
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
