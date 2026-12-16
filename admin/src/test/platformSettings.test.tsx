import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PlatformSettingsPage } from "../pages/PlatformSettingsPage";
import { jsonResponse, renderWithAuth, stubFetch, type RecordedCall } from "./helpers";

const BASE_SETTINGS = {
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
  updated_by: null,
  updated_at: "2026-12-01T00:00:00Z",
};

afterEach(() => vi.unstubAllGlobals());

describe("PlatformSettingsPage", () => {
  it("blocks submit when weight sum != 1.000 and patches changed fields when valid", async () => {
    const calls = stubFetch((c: RecordedCall) => {
      if (c.method === "GET") return jsonResponse(BASE_SETTINGS);
      if (c.method === "PATCH") {
        return jsonResponse({
          ...BASE_SETTINGS,
          weight_distance: "0.400",
          weight_rating: "0.400",
          weight_reliability: "0.200",
          updated_at: "2026-12-02T00:00:00Z",
        });
      }
      return undefined;
    });

    renderWithAuth(<PlatformSettingsPage />, { isSuperAdmin: true });
    const distInput = await screen.findByLabelText("Weight distance");

    await userEvent.clear(distInput);
    await userEvent.type(distInput, "0.600");
    expect(screen.getByText("1.100")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /save platform settings/i })).toBeDisabled();

    const ratingInput = screen.getByLabelText("Weight rating");
    await userEvent.clear(distInput);
    await userEvent.type(distInput, "0.400");
    await userEvent.clear(ratingInput);
    await userEvent.type(ratingInput, "0.400");
    expect(screen.getByText("1.000")).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText(/change reason/i), "rebalance weights");
    await userEvent.click(screen.getByRole("button", { name: /save platform settings/i }));

    expect(await screen.findByText(/platform settings updated/i)).toBeInTheDocument();
    const patchCalls = calls.filter((c) => c.method === "PATCH");
    expect(patchCalls).toHaveLength(1);
    expect(patchCalls[0].url).toContain("/api/v1/admin/platform-settings");
    expect(patchCalls[0].body).toEqual({
      weight_distance: "0.400",
      weight_rating: "0.400",
      reason: "rebalance weights",
    });
  });
});
