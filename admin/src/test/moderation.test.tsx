import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ModerationPage } from "../pages/ModerationPage";
import { jsonResponse, renderWithAuth, stubFetch, type RecordedCall } from "./helpers";

const LISTING_ID = "11111111-1111-4111-8111-111111111111";
const REVIEW_ID = "22222222-2222-4222-8222-222222222222";
const AUDIT = "99999999-9999-4999-8999-999999999999";

afterEach(() => vi.unstubAllGlobals());

function cards() {
  const listing = within(screen.getByRole("heading", { name: "Moderate listing" }).closest(".card") as HTMLElement);
  const review = within(screen.getByRole("heading", { name: "Moderate review" }).closest(".card") as HTMLElement);
  return { listing, review };
}

describe("ModerationPage", () => {
  it("blocks an invalid UUID without fetching", async () => {
    const calls = stubFetch(() => undefined);
    renderWithAuth(<ModerationPage />);
    const { listing } = cards();
    await userEvent.type(listing.getByLabelText("Listing ID"), "not-a-uuid");
    await userEvent.selectOptions(listing.getByLabelText(/new listing status/i), "HIDDEN_BY_ADMIN");
    await userEvent.type(listing.getByLabelText(/reason/i), "spam");
    await userEvent.click(listing.getByRole("button", { name: /apply listing moderation/i }));
    expect(await listing.findByText(/must be a valid uuid/i)).toBeInTheDocument();
    expect(calls).toHaveLength(0);
  });

  it("blocks an empty reason without fetching", async () => {
    const calls = stubFetch(() => undefined);
    renderWithAuth(<ModerationPage />);
    const { review } = cards();
    await userEvent.type(review.getByLabelText("Review ID"), REVIEW_ID);
    await userEvent.selectOptions(review.getByLabelText(/new review status/i), "HIDDEN_BY_ADMIN");
    await userEvent.click(review.getByRole("button", { name: /apply review moderation/i }));
    expect(await review.findByText(/reason is required/i)).toBeInTheDocument();
    expect(calls).toHaveLength(0);
  });

  it("moderates a listing with the right path and body", async () => {
    const calls = stubFetch((c: RecordedCall) =>
      jsonResponse({
        listing_id: LISTING_ID,
        seller_id: "s",
        moderation_status: "HIDDEN_BY_ADMIN",
        moderation_reason: c.body ? "spam" : null,
        moderated_by: "m",
        moderated_at: "2026-12-02T00:00:00Z",
        audit_log_id: AUDIT,
      }),
    );
    renderWithAuth(<ModerationPage />);
    const { listing } = cards();
    await userEvent.type(listing.getByLabelText("Listing ID"), LISTING_ID);
    await userEvent.selectOptions(listing.getByLabelText(/new listing status/i), "HIDDEN_BY_ADMIN");
    await userEvent.type(listing.getByLabelText(/reason/i), "spam");
    await userEvent.click(listing.getByRole("button", { name: /apply listing moderation/i }));
    expect(await listing.findByText(new RegExp(AUDIT))).toBeInTheDocument();
    expect(calls).toHaveLength(1);
    expect(calls[0].method).toBe("POST");
    expect(calls[0].url).toContain(`/api/v1/admin/listings/${LISTING_ID}/moderate`);
    expect(calls[0].body).toEqual({ moderation_status: "HIDDEN_BY_ADMIN", reason: "spam" });
  });

  it("moderates a review with the right path and body", async () => {
    const calls = stubFetch(() =>
      jsonResponse({
        review_id: REVIEW_ID,
        seller_id: "s",
        moderation_status: "PUBLISHED",
        moderation_reason: "ok",
        seller_rating_count: 4,
        seller_rating_sum: 18,
        moderated_by: "m",
        moderated_at: "2026-12-02T00:00:00Z",
        audit_log_id: AUDIT,
      }),
    );
    renderWithAuth(<ModerationPage />);
    const { review } = cards();
    await userEvent.type(review.getByLabelText("Review ID"), REVIEW_ID);
    await userEvent.selectOptions(review.getByLabelText(/new review status/i), "PUBLISHED");
    await userEvent.type(review.getByLabelText(/reason/i), "restored after appeal");
    await userEvent.click(review.getByRole("button", { name: /apply review moderation/i }));
    expect(await review.findByText(new RegExp(AUDIT))).toBeInTheDocument();
    expect(calls[0].url).toContain(`/api/v1/admin/reviews/${REVIEW_ID}/moderate`);
    expect(calls[0].body).toEqual({ moderation_status: "PUBLISHED", reason: "restored after appeal" });
  });

  it("shows 404 and 403 errors", async () => {
    let n = 0;
    stubFetch(() => {
      n += 1;
      return n === 1
        ? jsonResponse({ error: { code: "NOT_FOUND", message: "Listing not found" } }, 404)
        : jsonResponse({ error: { code: "FORBIDDEN_ROLE", message: "No access" } }, 403);
    });
    renderWithAuth(<ModerationPage />);
    const { listing, review } = cards();
    await userEvent.type(listing.getByLabelText("Listing ID"), LISTING_ID);
    await userEvent.selectOptions(listing.getByLabelText(/new listing status/i), "ACTIVE");
    await userEvent.type(listing.getByLabelText(/reason/i), "why");
    await userEvent.click(listing.getByRole("button", { name: /apply listing moderation/i }));
    expect(await listing.findByText("NOT_FOUND")).toBeInTheDocument();

    await userEvent.type(review.getByLabelText("Review ID"), REVIEW_ID);
    await userEvent.selectOptions(review.getByLabelText(/new review status/i), "PUBLISHED");
    await userEvent.type(review.getByLabelText(/reason/i), "why");
    await userEvent.click(review.getByRole("button", { name: /apply review moderation/i }));
    expect(await review.findByText("FORBIDDEN_ROLE")).toBeInTheDocument();
  });

  it("account moderation hides super_admin actions for operational_admin and shows them for super_admin", async () => {
    const { unmount } = renderWithAuth(<ModerationPage />, { isSuperAdmin: false });
    const opsSelect = screen.getByLabelText("Moderation action");
    expect(within(opsSelect).queryByRole("option", { name: "PERMANENT_BAN" })).not.toBeInTheDocument();
    expect(
      within(opsSelect).queryByRole("option", { name: "INDEFINITE_SUSPENSION" }),
    ).not.toBeInTheDocument();
    expect(
      within(opsSelect).getByRole("option", { name: "TEMP_CUSTOMER_RESTRICTION" }),
    ).toBeInTheDocument();
    unmount();

    renderWithAuth(<ModerationPage />, { isSuperAdmin: true });
    const superSelect = screen.getByLabelText("Moderation action");
    expect(within(superSelect).getByRole("option", { name: "PERMANENT_BAN" })).toBeInTheDocument();
    expect(
      within(superSelect).getByRole("option", { name: "INDEFINITE_SUSPENSION" }),
    ).toBeInTheDocument();
  });

  it("submits account moderation action to /api/v1/admin/moderation/actions", async () => {
    const calls = stubFetch(() =>
      jsonResponse({
        id: "33333333-3333-4333-8333-333333333333",
        target_user_id: LISTING_ID,
        target_seller_id: null,
        trigger_source: "OP09_3_FAILED_HANDOVERS",
        action_type: "TEMP_CUSTOMER_RESTRICTION",
        duration_days: 7,
        expires_at: "2026-12-09T00:00:00Z",
        is_active: true,
        reason: "3 failed handovers",
        acted_by: "m",
        acted_by_role: "operational_admin",
        created_at: "2026-12-02T00:00:00Z",
        audit_log_id: AUDIT,
      }),
    );

    renderWithAuth(<ModerationPage />, { isSuperAdmin: false });
    const acct = within(
      screen.getByRole("heading", { name: "Account moderation" }).closest(".card") as HTMLElement,
    );
    await userEvent.type(acct.getByLabelText("Target User ID"), LISTING_ID);
    await userEvent.selectOptions(acct.getByLabelText("Trigger source"), "OP09_3_FAILED_HANDOVERS");
    await userEvent.selectOptions(
      acct.getByLabelText("Moderation action"),
      "TEMP_CUSTOMER_RESTRICTION",
    );
    await userEvent.type(acct.getByLabelText("Duration (days)"), "7");
    await userEvent.type(acct.getByLabelText(/reason/i), "3 failed handovers");
    await userEvent.click(acct.getByRole("button", { name: /apply account moderation/i }));

    expect(await acct.findByText(new RegExp(AUDIT))).toBeInTheDocument();
    expect(calls).toHaveLength(1);
    expect(calls[0].method).toBe("POST");
    expect(calls[0].url).toContain("/api/v1/admin/moderation/actions");
    expect(calls[0].body).toEqual({
      target_user_id: LISTING_ID,
      trigger_source: "OP09_3_FAILED_HANDOVERS",
      action_type: "TEMP_CUSTOMER_RESTRICTION",
      duration_days: 7,
      reason: "3 failed handovers",
    });
  });
});
