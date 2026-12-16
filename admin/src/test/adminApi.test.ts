import { describe, expect, it, vi } from "vitest";
import { ApiRequestError } from "../lib/api";
import {
  clampLimit,
  createAccountModeration,
  createAdminUser,
  createArea,
  createCity,
  createMarketplaceCategory,
  decideSuggestion,
  decideVerification,
  getPlatformSettings,
  getVerificationRequest,
  listAdminComplaints,
  listAdminUsers,
  listAuditLogs,
  listCities,
  listCityAreas,
  listCodDiscrepancies,
  listGlobalSuggestions,
  listOrderEscalations,
  listPendingFailedHandovers,
  listVerificationQueue,
  moderateListing,
  moderateReview,
  resolveCodDiscrepancy,
  resolveComplaint,
  resolvePrepCancel,
  revokeAdminUser,
  updateArea,
  updateCity,
  updateMarketplaceCategory,
  updatePlatformSettings,
  verifyFailedHandover,
} from "../lib/adminApi";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const BASE = "http://api.test";

describe("adminApi", () => {
  it("clampLimit keeps 1..30", () => {
    expect(clampLimit(undefined)).toBe(30);
    expect(clampLimit(0)).toBe(1);
    expect(clampLimit(500)).toBe(30);
    expect(clampLimit(10)).toBe(10);
  });

  it("listVerificationQueue builds query, skips undefined, clamps limit, sends bearer", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      jsonResponse({ items: [], total: 0, limit: 30, offset: 0, has_more: false }),
    );
    await listVerificationQueue(
      "tok-1",
      { status: "ON_HOLD", limit: 999 },
      { baseUrl: BASE, fetchImpl: fetchImpl as unknown as typeof fetch },
    );
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe(`${BASE}/api/v1/admin/sellers/verification-queue?status=ON_HOLD&limit=30`);
    expect((init.headers as Headers).get("Authorization")).toBe("Bearer tok-1");
    expect(init.method).toBe("GET");
  });

  it("listVerificationQueue omits status when not provided", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      jsonResponse({ items: [], total: 0, limit: 30, offset: 30, has_more: false }),
    );
    await listVerificationQueue(
      "t",
      { offset: 30 },
      { baseUrl: BASE, fetchImpl: fetchImpl as unknown as typeof fetch },
    );
    expect(fetchImpl.mock.calls[0][0]).toBe(
      `${BASE}/api/v1/admin/sellers/verification-queue?limit=30&offset=30`,
    );
  });

  it("getVerificationRequest encodes path id", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({ id: "x" }));
    await getVerificationRequest(
      "t",
      { requestId: "a/b c" },
      { baseUrl: BASE, fetchImpl: fetchImpl as unknown as typeof fetch },
    );
    expect(fetchImpl.mock.calls[0][0]).toBe(
      `${BASE}/api/v1/admin/sellers/verification-requests/a%2Fb%20c`,
    );
  });

  it("decideVerification POSTs JSON body", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({ audit_log_id: "al-1" }));
    await decideVerification(
      "t",
      { requestId: "r1", body: { decision: "REJECT", reason: "blurry" } },
      { baseUrl: BASE, fetchImpl: fetchImpl as unknown as typeof fetch },
    );
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe(`${BASE}/api/v1/admin/sellers/verification-requests/r1/decision`);
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ decision: "REJECT", reason: "blurry" });
  });

  it("listGlobalSuggestions defaults status to PENDING", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      jsonResponse({ items: [], total: 0, limit: 30, offset: 0, has_more: false }),
    );
    await listGlobalSuggestions("t", {}, { baseUrl: BASE, fetchImpl: fetchImpl as unknown as typeof fetch });
    expect(fetchImpl.mock.calls[0][0]).toBe(
      `${BASE}/api/v1/admin/global-product-suggestions?status=PENDING&limit=30`,
    );
  });

  it("decideSuggestion, moderateListing, moderateReview hit the right paths", async () => {
    const fetchImpl = vi.fn().mockImplementation(async () => jsonResponse({}));
    const opts = { baseUrl: BASE, fetchImpl: fetchImpl as unknown as typeof fetch };
    await decideSuggestion("t", { suggestionId: "s1", body: { decision: "REJECT", review_notes: "dup" } }, opts);
    await moderateListing(
      "t",
      { listingId: "l1", body: { moderation_status: "HIDDEN_BY_ADMIN", reason: "spam" } },
      opts,
    );
    await moderateReview(
      "t",
      { reviewId: "v1", body: { moderation_status: "PUBLISHED", reason: "ok" } },
      opts,
    );
    expect(fetchImpl.mock.calls.map((c) => c[0])).toEqual([
      `${BASE}/api/v1/admin/global-product-suggestions/s1/decision`,
      `${BASE}/api/v1/admin/listings/l1/moderate`,
      `${BASE}/api/v1/admin/reviews/v1/moderate`,
    ]);
  });

  it("throws ApiRequestError with code and request id on error envelope", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      jsonResponse(
        { error: { code: "FORBIDDEN_ROLE", message: "nope", request_id: "req-7" } },
        403,
      ),
    );
    await expect(
      listVerificationQueue("t", {}, { baseUrl: BASE, fetchImpl: fetchImpl as unknown as typeof fetch }),
    ).rejects.toMatchObject({ code: "FORBIDDEN_ROLE", status: 403, requestId: "req-7" });
    await expect(
      listVerificationQueue("t", {}, { baseUrl: BASE, fetchImpl: fetchImpl as unknown as typeof fetch }),
    ).rejects.toBeInstanceOf(ApiRequestError);
  });

  it("M14 list endpoints build expected URLs and query params", async () => {
    const fetchImpl = vi.fn().mockImplementation(async () =>
      jsonResponse({ items: [], total: 0, limit: 30, offset: 0, has_more: false }),
    );
    const opts = { baseUrl: BASE, fetchImpl: fetchImpl as unknown as typeof fetch };

    await listOrderEscalations("t", { limit: 50, offset: 10 }, opts);
    await listAdminComplaints("t", { status: "UNDER_ADMIN_REVIEW", offset: 30 }, opts);
    await listCodDiscrepancies("t", { status: "DISCREPANCY_REPORTED" }, opts);
    await listPendingFailedHandovers("t", {}, opts);

    expect(fetchImpl.mock.calls.map((c) => c[0])).toEqual([
      `${BASE}/api/v1/admin/orders/escalations?limit=30&offset=10`,
      `${BASE}/api/v1/admin/complaints?status=UNDER_ADMIN_REVIEW&limit=30&offset=30`,
      `${BASE}/api/v1/admin/cod-discrepancies?status=DISCREPANCY_REPORTED&limit=30`,
      `${BASE}/api/v1/admin/failed-handovers/pending?limit=30`,
    ]);
  });

  it("M14 resolve/verify endpoints encode IDs and POST JSON bodies", async () => {
    const fetchImpl = vi.fn().mockImplementation(async () => jsonResponse({ audit_log_id: "al-1" }));
    const opts = { baseUrl: BASE, fetchImpl: fetchImpl as unknown as typeof fetch };

    await resolvePrepCancel(
      "t",
      { orderId: "ord/1", body: { decision: "APPROVE_CANCEL", reason: "out of stock" } },
      opts,
    );
    await resolveComplaint(
      "t",
      {
        complaintId: "cmp/1",
        body: { verdict: "RESOLVED_SELLER_REMEDY", notes: "refunded", issue_formal_warning: true },
      },
      opts,
    );
    await resolveCodDiscrepancy(
      "t",
      {
        discrepancyId: "disc/1",
        body: { verdict: "RESOLVED_ADJUSTED", admin_adjusted_cash_pkr: "150.00", notes: "verified" },
      },
      opts,
    );
    await verifyFailedHandover(
      "t",
      { orderId: "fh/1", body: { verdict: "VERIFIED_CUSTOMER_CAUSED", notes: "no answer" } },
      opts,
    );

    expect(fetchImpl.mock.calls.map((c) => [c[0], c[1].method, JSON.parse(c[1].body as string)])).toEqual([
      [
        `${BASE}/api/v1/admin/orders/ord%2F1/prep-cancel/resolve`,
        "POST",
        { decision: "APPROVE_CANCEL", reason: "out of stock" },
      ],
      [
        `${BASE}/api/v1/admin/complaints/cmp%2F1/resolve`,
        "POST",
        { verdict: "RESOLVED_SELLER_REMEDY", notes: "refunded", issue_formal_warning: true },
      ],
      [
        `${BASE}/api/v1/admin/cod-discrepancies/disc%2F1/resolve`,
        "POST",
        { verdict: "RESOLVED_ADJUSTED", admin_adjusted_cash_pkr: "150.00", notes: "verified" },
      ],
      [
        `${BASE}/api/v1/admin/failed-handovers/fh%2F1/verify`,
        "POST",
        { verdict: "VERIFIED_CUSTOMER_CAUSED", notes: "no answer" },
      ],
    ]);
  });

  it("M15 governance endpoints hit expected paths, methods, and clamped limits", async () => {
    const fetchImpl = vi.fn().mockImplementation(async () => jsonResponse({}));
    const opts = { baseUrl: BASE, fetchImpl: fetchImpl as unknown as typeof fetch };

    await createAccountModeration(
      "t",
      {
        body: {
          target_user_id: "u1",
          trigger_source: "MANUAL",
          action_type: "FORMAL_WARNING",
          reason: "late",
        },
      },
      opts,
    );
    await listAdminUsers("t", { includeRevoked: true, limit: 100, offset: 30 }, opts);
    await createAdminUser("t", { body: { email: "a@b.pk", password: "password123", full_name: "A" } }, opts);
    await revokeAdminUser("t", { userId: "u/1" }, opts);
    await getPlatformSettings("t", opts);
    await updatePlatformSettings("t", { body: { default_commission_rate_bps: 300 } }, opts);
    await listCities("t", opts);
    await createCity(
      "t",
      { body: { slug: "lahore", name_en: "Lahore", name_ur: "لاہور", center_lat: 31.5, center_lng: 74.3 } },
      opts,
    );
    await updateCity("t", { cityId: "c/1", body: { is_active: true } }, opts);
    await listCityAreas({ cityId: "c/1" }, "t", opts);
    await createArea(
      "t",
      { body: { city_id: "c1", name_en: "Gulberg", name_ur: "گلبرگ", centroid_lat: 31.5, centroid_lng: 74.3 } },
      opts,
    );
    await updateArea("t", { areaId: "a/1", body: { is_active: false } }, opts);
    await createMarketplaceCategory(
      "t",
      { body: { slug: "greens", name_en: "Greens", name_ur: "سبزیاں" } },
      opts,
    );
    await updateMarketplaceCategory("t", { categoryId: "cat/1", body: { display_order: 2 } }, opts);
    await listAuditLogs(
      "t",
      { actionType: "CITY_CREATED", targetEntityType: "cities", adminUserId: "u1", limit: 99 },
      opts,
    );

    expect(fetchImpl.mock.calls.map((c) => [c[0], c[1].method])).toEqual([
      [`${BASE}/api/v1/admin/moderation/actions`, "POST"],
      [`${BASE}/api/v1/admin/users?include_revoked=true&limit=30&offset=30`, "GET"],
      [`${BASE}/api/v1/admin/users`, "POST"],
      [`${BASE}/api/v1/admin/users/u%2F1`, "DELETE"],
      [`${BASE}/api/v1/admin/platform-settings`, "GET"],
      [`${BASE}/api/v1/admin/platform-settings`, "PATCH"],
      [`${BASE}/api/v1/cities`, "GET"],
      [`${BASE}/api/v1/admin/cities`, "POST"],
      [`${BASE}/api/v1/admin/cities/c%2F1`, "PATCH"],
      [`${BASE}/api/v1/cities/c%2F1/areas`, "GET"],
      [`${BASE}/api/v1/admin/areas`, "POST"],
      [`${BASE}/api/v1/admin/areas/a%2F1`, "PATCH"],
      [`${BASE}/api/v1/admin/marketplace-categories`, "POST"],
      [`${BASE}/api/v1/admin/marketplace-categories/cat%2F1`, "PATCH"],
      [
        `${BASE}/api/v1/admin/audit-logs?action_type=CITY_CREATED&target_entity_type=cities&admin_user_id=u1&limit=30`,
        "GET",
      ],
    ]);
  });
});
