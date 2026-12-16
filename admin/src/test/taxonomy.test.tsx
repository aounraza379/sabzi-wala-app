import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TaxonomyPage } from "../pages/TaxonomyPage";
import { jsonResponse, renderWithAuth, stubFetch, type RecordedCall } from "./helpers";

const CITY_ID = "11111111-1111-4111-8111-111111111111";
const AREA_ID = "22222222-2222-4222-8222-222222222222";
const CAT_ID = "33333333-3333-4333-8333-333333333333";
const AUDIT = "99999999-9999-4999-8999-999999999999";

afterEach(() => vi.unstubAllGlobals());

describe("TaxonomyPage", () => {
  it("loads cities, creates a city, switches to areas and categories", async () => {
    const calls = stubFetch((c: RecordedCall) => {
      if (c.method === "GET" && c.url.endsWith("/api/v1/cities")) {
        return jsonResponse({
          items: [
            {
              id: CITY_ID,
              slug: "lahore",
              name_en: "Lahore",
              name_ur: "لاہور",
              timezone: "Asia/Karachi",
              center_lat: 31.5204,
              center_lng: 74.3587,
            },
          ],
        });
      }
      if (c.method === "GET" && c.url.includes(`/api/v1/cities/${CITY_ID}/areas`)) {
        return jsonResponse({
          city_id: CITY_ID,
          items: [
            {
              id: AREA_ID,
              city_id: CITY_ID,
              name_en: "Gulberg",
              name_ur: "گلبرگ",
              centroid_lat: 31.51,
              centroid_lng: 74.35,
            },
          ],
        });
      }
      if (c.method === "POST" && c.url.endsWith("/api/v1/admin/cities")) {
        return jsonResponse(
          {
            id: "44444444-4444-4444-8444-444444444444",
            slug: "karachi",
            name_en: "Karachi",
            name_ur: "کراچی",
            timezone: "Asia/Karachi",
            center_lat: 24.86,
            center_lng: 67.01,
            is_active: false,
            created_at: "2026-12-02T00:00:00Z",
            audit_log_id: AUDIT,
          },
          201,
        );
      }
      if (c.method === "POST" && c.url.endsWith("/api/v1/admin/marketplace-categories")) {
        return jsonResponse(
          {
            id: CAT_ID,
            parent_id: null,
            slug: "leafy-greens",
            name_en: "Leafy Greens",
            name_ur: "پتوں والی سبزیاں",
            display_order: 1,
            is_active: true,
            created_at: "2026-12-02T00:00:00Z",
            audit_log_id: AUDIT,
          },
          201,
        );
      }
      return undefined;
    });

    renderWithAuth(<TaxonomyPage />, { isSuperAdmin: true });
    expect(await screen.findByText("Lahore")).toBeInTheDocument();

    // Switch to Areas tab
    await userEvent.click(screen.getByRole("tab", { name: "Areas" }));
    expect(await screen.findByText("Gulberg")).toBeInTheDocument();

    // Switch to Marketplace Categories tab and create a category
    await userEvent.click(screen.getByRole("tab", { name: "Marketplace Categories" }));
    await userEvent.type(screen.getByLabelText("Slug"), "leafy-greens");
    const nameEnInputs = screen.getAllByLabelText("Name (EN)");
    const nameUrInputs = screen.getAllByLabelText("Name (UR)");
    await userEvent.type(nameEnInputs[0], "Leafy Greens");
    await userEvent.type(nameUrInputs[0], "پتوں والی سبزیاں");
    await userEvent.click(screen.getByRole("button", { name: /create category/i }));

    expect(await screen.findByText(new RegExp(`Category created: Leafy Greens.*${AUDIT}`))).toBeInTheDocument();
    const catPosts = calls.filter(
      (c) => c.method === "POST" && c.url.endsWith("/api/v1/admin/marketplace-categories"),
    );
    expect(catPosts).toHaveLength(1);
  });
});
