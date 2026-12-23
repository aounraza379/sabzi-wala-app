import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FailedHandoversPage } from "../pages/FailedHandoversPage";
import { PlatformSettingsPage } from "../pages/PlatformSettingsPage";
import { jsonResponse, renderWithAuth, stubFetch, type RecordedCall } from "./helpers";

const COD_SETTINGS = {
  singleton_key: "default",
  gps_snap_threshold_km: "5.00",
  pickup_default_radius_km: "10.00",
  pickup_city_cap_km: "25.00",
  weight_distance: "0.500",
  weight_rating: "0.300",
  weight_reliability: "0.200",
  rating_prior: "4.20",
  rating_smoothing_m: 10,
  reliability_prior: "0.850",
  reliability_smoothing_m: 10,
  default_commission_rate_bps: 250,
  default_platform_fee_pkr: "20.00",
  cod_new_user_cap_pkr: "2000.00",
  cod_trusted_cap_pkr: "10000.00",
  cod_watchlist_cap_pkr: "1500.00",
  cod_trusted_min_orders: 2,
  cod_pickup_only_strikes: 2,
  cod_auto_restrict_strikes: 3,
  cod_auto_restrict_days: 7,
  updated_by: null,
  updated_at: "2026-12-01T00:00:00Z",
};

afterEach(() => vi.unstubAllGlobals());

describe("Milestone 2: Smart COD Trust & Strike Rules (Admin Web)", () => {
  it("validates and patches all 7 Smart COD Trust fields on PlatformSettingsPage", async () => {
    const calls = stubFetch((c: RecordedCall) => {
      if (c.method === "GET") return jsonResponse(COD_SETTINGS);
      if (c.method === "PATCH") {
        return jsonResponse({
          ...COD_SETTINGS,
          cod_new_user_cap_pkr: "2500.00",
          cod_auto_restrict_strikes: 4,
          cod_auto_restrict_days: 10,
          updated_at: "2026-12-03T00:00:00Z",
        });
      }
      return undefined;
    });

    renderWithAuth(<PlatformSettingsPage />, { isSuperAdmin: true });
    const newCapInput = await screen.findByLabelText("New buyer COD cap (PKR)");
    expect(newCapInput).toHaveValue("2000.00");
    expect(screen.getByLabelText("Trusted buyer COD cap (PKR)")).toHaveValue("10000.00");
    expect(screen.getByLabelText("Watchlist / Pickup-Only COD cap (PKR)")).toHaveValue("1500.00");
    expect(screen.getByLabelText("Trusted buyer min completed orders")).toHaveValue("2");
    expect(screen.getByLabelText("Pickup-only strike threshold (30d)")).toHaveValue("2");
    expect(screen.getByLabelText("Auto-restrict strike threshold (30d)")).toHaveValue("3");
    expect(screen.getByLabelText("Auto-restrict duration (1–14 days)")).toHaveValue("7");

    // Invalid cross-field strikes (auto_restrict < pickup_only) shows validation error
    const autoStrikesInput = screen.getByLabelText("Auto-restrict strike threshold (30d)");
    await userEvent.clear(autoStrikesInput);
    await userEvent.type(autoStrikesInput, "1");
    await userEvent.click(screen.getByRole("button", { name: /save platform settings/i }));
    expect(
      await screen.findByText(/auto-restrict strike threshold must be greater than or equal/i),
    ).toBeInTheDocument();

    // Fix values and submit
    await userEvent.clear(newCapInput);
    await userEvent.type(newCapInput, "2500.00");
    await userEvent.clear(autoStrikesInput);
    await userEvent.type(autoStrikesInput, "4");
    const daysInput = screen.getByLabelText("Auto-restrict duration (1–14 days)");
    await userEvent.clear(daysInput);
    await userEvent.type(daysInput, "10");

    await userEvent.click(screen.getByRole("button", { name: /save platform settings/i }));
    expect(await screen.findByText(/platform settings updated/i)).toBeInTheDocument();

    const patchCalls = calls.filter((c) => c.method === "PATCH");
    expect(patchCalls).toHaveLength(1);
    expect(patchCalls[0].body).toEqual({
      cod_new_user_cap_pkr: "2500.00",
      cod_auto_restrict_strikes: 4,
      cod_auto_restrict_days: 10,
    });
  });

  it("displays customer trust tier badge and strike/completed counts on FailedHandoversPage", async () => {
    stubFetch((c: RecordedCall) => {
      if (c.method === "GET" && c.url.includes("/admin/failed-handovers/pending")) {
        return jsonResponse({
          items: [
            {
              order_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
              order_number: "SW-9001",
              customer_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
              seller_id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
              fulfilment_type: "DELIVERY",
              total_cod_due_pkr: "1200.00",
              failed_handover_at: "2026-12-09T10:00:00Z",
              failed_handover_reason: "CUS_REFUSED_COD",
              failed_handover_evidence_note: "Buyer refused at gate",
              failed_handover_image_signed_url: null,
              failed_handover_admin_status: "PENDING_REVIEW",
              customer_trust: {
                tier: "PICKUP_ONLY",
                completed_orders: 1,
                verified_refusals_30d: 2,
                max_cod_pkr: "1500.00",
              },
              created_at: "2026-12-09T09:00:00Z",
            },
          ],
          total: 1,
          limit: 30,
          offset: 0,
          has_more: false,
        });
      }
      return undefined;
    });

    renderWithAuth(<FailedHandoversPage />);
    expect(await screen.findByText("PICKUP_ONLY")).toBeInTheDocument();
    expect(screen.getByText(/1 completed · 2 strike\(s\)/i)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /review sw-9001/i }));
    expect(screen.getByText(/Cap PKR 1500\.00/i)).toBeInTheDocument();
  });
});
