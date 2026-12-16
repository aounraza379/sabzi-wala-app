import { apiFetch } from "./api";
import type {
  AccountModerationBody,
  AccountModerationResult,
  AdminAreaCreateBody,
  AdminAreaResult,
  AdminAreaUpdateBody,
  AdminAuditLogItem,
  AdminCityCreateBody,
  AdminCityResult,
  AdminCityUpdateBody,
  AdminCodDiscrepancyItem,
  AdminComplaintItem,
  AdminMarketplaceCategoryCreateBody,
  AdminMarketplaceCategoryResult,
  AdminMarketplaceCategoryUpdateBody,
  AdminUserCreateBody,
  AdminUserCreateResult,
  AdminUserItem,
  AdminUserRevokeResult,
  AreasResponse,
  CitiesResponse,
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
  PlatformSettings,
  PlatformSettingsUpdateBody,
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

function buildQuery(params: Record<string, string | number | boolean | undefined>): string {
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

function patch<T>(path: string, token: string, body: unknown, opts: AdminApiOptions): Promise<T> {
  return apiFetch<T>(path, {
    method: "PATCH",
    token,
    body: JSON.stringify(body),
    baseUrl: opts.baseUrl,
    fetchImpl: opts.fetchImpl,
    signal: opts.signal,
  });
}

function del<T>(path: string, token: string, opts: AdminApiOptions): Promise<T> {
  return apiFetch<T>(path, {
    method: "DELETE",
    token,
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

// ---- M15: Account Moderation ------------------------------------------------

export function createAccountModeration(
  token: string,
  args: { body: AccountModerationBody },
  opts: AdminApiOptions = {},
): Promise<AccountModerationResult> {
  return post("/api/v1/admin/moderation/actions", token, args.body, opts);
}

// ---- M15: Admin Users (super_admin ONLY) ------------------------------------

export function listAdminUsers(
  token: string,
  args: { includeRevoked?: boolean; limit?: number; offset?: number } = {},
  opts: AdminApiOptions = {},
): Promise<PaginatedResponse<AdminUserItem>> {
  const query = buildQuery({
    include_revoked: args.includeRevoked ? true : undefined,
    limit: clampLimit(args.limit),
    offset: args.offset !== undefined ? Math.max(0, Math.trunc(args.offset)) : undefined,
  });
  return get(`/api/v1/admin/users${query}`, token, opts);
}

export function createAdminUser(
  token: string,
  args: { body: AdminUserCreateBody },
  opts: AdminApiOptions = {},
): Promise<AdminUserCreateResult> {
  return post("/api/v1/admin/users", token, args.body, opts);
}

export function revokeAdminUser(
  token: string,
  args: { userId: string },
  opts: AdminApiOptions = {},
): Promise<AdminUserRevokeResult> {
  return del(`/api/v1/admin/users/${encodeURIComponent(args.userId)}`, token, opts);
}

// ---- M15: Platform Settings (super_admin ONLY) ------------------------------

export function getPlatformSettings(
  token: string,
  opts: AdminApiOptions = {},
): Promise<PlatformSettings> {
  return get("/api/v1/admin/platform-settings", token, opts);
}

export function updatePlatformSettings(
  token: string,
  args: { body: PlatformSettingsUpdateBody },
  opts: AdminApiOptions = {},
): Promise<PlatformSettings> {
  return patch("/api/v1/admin/platform-settings", token, args.body, opts);
}

// ---- M15: Taxonomy (Cities, Areas, Marketplace Categories) ------------------

export function listCities(
  token?: string,
  opts: AdminApiOptions = {},
): Promise<CitiesResponse> {
  return apiFetch<CitiesResponse>("/api/v1/cities", {
    method: "GET",
    token,
    baseUrl: opts.baseUrl,
    fetchImpl: opts.fetchImpl,
    signal: opts.signal,
  });
}

export function createCity(
  token: string,
  args: { body: AdminCityCreateBody },
  opts: AdminApiOptions = {},
): Promise<AdminCityResult> {
  return post("/api/v1/admin/cities", token, args.body, opts);
}

export function updateCity(
  token: string,
  args: { cityId: string; body: AdminCityUpdateBody },
  opts: AdminApiOptions = {},
): Promise<AdminCityResult> {
  return patch(`/api/v1/admin/cities/${encodeURIComponent(args.cityId)}`, token, args.body, opts);
}

export function listCityAreas(
  args: { cityId: string },
  token?: string,
  opts: AdminApiOptions = {},
): Promise<AreasResponse> {
  return apiFetch<AreasResponse>(
    `/api/v1/cities/${encodeURIComponent(args.cityId)}/areas`,
    {
      method: "GET",
      token,
      baseUrl: opts.baseUrl,
      fetchImpl: opts.fetchImpl,
      signal: opts.signal,
    },
  );
}

export function createArea(
  token: string,
  args: { body: AdminAreaCreateBody },
  opts: AdminApiOptions = {},
): Promise<AdminAreaResult> {
  return post("/api/v1/admin/areas", token, args.body, opts);
}

export function updateArea(
  token: string,
  args: { areaId: string; body: AdminAreaUpdateBody },
  opts: AdminApiOptions = {},
): Promise<AdminAreaResult> {
  return patch(`/api/v1/admin/areas/${encodeURIComponent(args.areaId)}`, token, args.body, opts);
}

export function createMarketplaceCategory(
  token: string,
  args: { body: AdminMarketplaceCategoryCreateBody },
  opts: AdminApiOptions = {},
): Promise<AdminMarketplaceCategoryResult> {
  return post("/api/v1/admin/marketplace-categories", token, args.body, opts);
}

export function updateMarketplaceCategory(
  token: string,
  args: { categoryId: string; body: AdminMarketplaceCategoryUpdateBody },
  opts: AdminApiOptions = {},
): Promise<AdminMarketplaceCategoryResult> {
  return patch(
    `/api/v1/admin/marketplace-categories/${encodeURIComponent(args.categoryId)}`,
    token,
    args.body,
    opts,
  );
}

// ---- M15: Audit Logs (super_admin ONLY) -------------------------------------

export function listAuditLogs(
  token: string,
  args: {
    actionType?: string;
    targetEntityType?: string;
    adminUserId?: string;
    limit?: number;
    offset?: number;
  } = {},
  opts: AdminApiOptions = {},
): Promise<PaginatedResponse<AdminAuditLogItem>> {
  const query = buildQuery({
    action_type: args.actionType?.trim() || undefined,
    target_entity_type: args.targetEntityType?.trim() || undefined,
    admin_user_id: args.adminUserId?.trim() || undefined,
    limit: clampLimit(args.limit),
    offset: args.offset !== undefined ? Math.max(0, Math.trunc(args.offset)) : undefined,
  });
  return get(`/api/v1/admin/audit-logs${query}`, token, opts);
}
