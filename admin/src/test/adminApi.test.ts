import { describe, expect, it, vi } from "vitest";
import { ApiRequestError } from "../lib/api";
import {
  clampLimit,
  decideSuggestion,
  decideVerification,
  getVerificationRequest,
  listGlobalSuggestions,
  listVerificationQueue,
  moderateListing,
  moderateReview,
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
});
