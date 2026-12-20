import { screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DashboardOverviewPage } from "../pages/PlaceholderPages";
import { jsonResponse, renderWithAuth, stubFetch } from "./helpers";

afterEach(() => vi.unstubAllGlobals());

function paginated(total: number) {
  return jsonResponse({
    items: [],
    total,
    limit: 1,
    offset: 0,
    has_more: total > 0,
  });
}

describe("DashboardOverviewPage", () => {
  it("renders live pending counts for all 6 queues, links to all 6 routes, and hides milestone/technical text", async () => {
    const calls = stubFetch(({ url }) => {
      if (url.includes("/api/v1/admin/sellers/verification-queue")) return paginated(4);
      if (url.includes("/api/v1/admin/global-product-suggestions")) return paginated(7);
      if (url.includes("/api/v1/admin/orders/escalations")) return paginated(2);
      if (url.includes("/api/v1/admin/complaints")) return paginated(5);
      if (url.includes("/api/v1/admin/cod-discrepancies")) return paginated(3);
      if (url.includes("/api/v1/admin/failed-handovers/pending")) return paginated(1);
      return paginated(0);
    });

    renderWithAuth(
      <MemoryRouter>
        <DashboardOverviewPage />
      </MemoryRouter>,
      { isSuperAdmin: true },
    );

    await waitFor(() => {
      expect(screen.getByTestId("dashboard-count-verifications")).toHaveTextContent("4");
      expect(screen.getByTestId("dashboard-count-suggestions")).toHaveTextContent("7");
      expect(screen.getByTestId("dashboard-count-escalations")).toHaveTextContent("2");
      expect(screen.getByTestId("dashboard-count-complaints")).toHaveTextContent("5");
      expect(screen.getByTestId("dashboard-count-codDiscrepancies")).toHaveTextContent("3");
      expect(screen.getByTestId("dashboard-count-failedHandovers")).toHaveTextContent("1");
    });

    // Verify all 6 routes
    expect(screen.getByTestId("dashboard-card-verifications")).toHaveAttribute(
      "href",
      "/verifications",
    );
    expect(screen.getByTestId("dashboard-card-suggestions")).toHaveAttribute(
      "href",
      "/global-library",
    );
    expect(screen.getByTestId("dashboard-card-escalations")).toHaveAttribute(
      "href",
      "/escalations",
    );
    expect(screen.getByTestId("dashboard-card-complaints")).toHaveAttribute("href", "/complaints");
    expect(screen.getByTestId("dashboard-card-codDiscrepancies")).toHaveAttribute(
      "href",
      "/cod-discrepancies",
    );
    expect(screen.getByTestId("dashboard-card-failedHandovers")).toHaveAttribute(
      "href",
      "/failed-handovers",
    );

    // Every request used limit=1
    expect(calls).toHaveLength(6);
    for (const call of calls) {
      expect(call.url).toContain("limit=1");
    }

    // No milestone or technical API text appears
    expect(screen.queryByText(/Milestone M13/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Milestone M14/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Milestone M15/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/GET \/api\/v1\/auth\/me/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/PostgreSQL/i)).not.toBeInTheDocument();
  });

  it("falls back gracefully to '—' when one or more queue API calls fail", async () => {
    stubFetch(({ url }) => {
      if (url.includes("/api/v1/admin/sellers/verification-queue")) return paginated(9);
      if (url.includes("/api/v1/admin/global-product-suggestions")) {
        return Promise.reject(new Error("Network error"));
      }
      if (url.includes("/api/v1/admin/orders/escalations")) {
        return jsonResponse({ error: { code: "INTERNAL_ERROR", message: "boom" } }, 500);
      }
      if (url.includes("/api/v1/admin/complaints")) return paginated(0);
      if (url.includes("/api/v1/admin/cod-discrepancies")) {
        return Promise.reject(new Error("Offline"));
      }
      if (url.includes("/api/v1/admin/failed-handovers/pending")) return paginated(6);
      return paginated(0);
    });

    renderWithAuth(
      <MemoryRouter>
        <DashboardOverviewPage />
      </MemoryRouter>,
      { isSuperAdmin: false },
    );

    await waitFor(() => {
      expect(screen.getByTestId("dashboard-count-verifications")).toHaveTextContent("9");
      expect(screen.getByTestId("dashboard-count-complaints")).toHaveTextContent("0");
      expect(screen.getByTestId("dashboard-count-failedHandovers")).toHaveTextContent("6");
    });

    expect(screen.getByTestId("dashboard-count-suggestions")).toHaveTextContent("—");
    expect(screen.getByTestId("dashboard-count-escalations")).toHaveTextContent("—");
    expect(screen.getByTestId("dashboard-count-codDiscrepancies")).toHaveTextContent("—");
  });
});
