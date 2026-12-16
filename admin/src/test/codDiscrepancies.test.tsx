import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CodDiscrepanciesPage } from "../pages/CodDiscrepanciesPage";
import { jsonResponse, renderWithAuth, stubFetch } from "./helpers";

const DISC_ID = "11111111-1111-4111-8111-111111111111";
const ORDER_ID = "22222222-2222-4222-8222-222222222222";
const AUDIT_ID = "33333333-3333-4333-8333-333333333333";
const SECRET_PATH = "dispute-evidence/secret-cod/receipt.png";

function discrepanciesResponse() {
  return {
    items: [
      {
        id: DISC_ID,
        order_id: ORDER_ID,
        order_number: "SW-3003",
        order_status: "DELIVERED_PENDING_CONFIRM",
        payment_status: "DISCREPANCY_REPORTED",
        customer_id: "44444444-4444-4444-8444-444444444444",
        seller_id: "55555555-5555-4555-8555-555555555555",
        reported_by: "44444444-4444-4444-8444-444444444444",
        reported_by_role: "customer",
        expected_cash_pkr: "200.00",
        claimed_cash_pkr: "150.00",
        description: "Paid 150 after missing item",
        status: "DISCREPANCY_REPORTED",
        admin_adjusted_cash_pkr: null,
        admin_verdict_notes: null,
        resolved_by: null,
        resolved_at: null,
        created_at: "2026-12-01T14:00:00Z",
        evidence_files: [
          {
            id: "ev-cod-1",
            uploaded_by: "44444444-4444-4444-8444-444444444444",
            storage_path: SECRET_PATH,
            mime_type: "image/png",
            file_size_bytes: 1024,
            signed_url: "https://signed.example/receipt.png",
            expires_in_seconds: 300,
            created_at: "2026-12-01T14:01:00Z",
          },
        ],
      },
    ],
    total: 1,
    limit: 30,
    offset: 0,
    has_more: false,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("CodDiscrepanciesPage", () => {
  it("exposes exact DB/API status filter options", async () => {
    const calls = stubFetch((c) => {
      if (c.url.includes("/admin/cod-discrepancies")) return jsonResponse(discrepanciesResponse());
      return undefined;
    });
    renderWithAuth(<CodDiscrepanciesPage />);
    const select = await screen.findByLabelText("Status");
    const optionValues = Array.from((select as HTMLSelectElement).options).map((o) => o.value);
    expect(optionValues).toEqual([
      "",
      "DISCREPANCY_REPORTED",
      "UNDER_ADMIN_INVESTIGATION",
      "RESOLVED_ADJUSTED",
      "RESOLVED_CONFIRMED",
    ]);

    await userEvent.selectOptions(select, "RESOLVED_ADJUSTED");
    await waitFor(() =>
      expect(calls.some((c) => c.url.includes("status=RESOLVED_ADJUSTED"))).toBe(true),
    );
  });

  it("never renders storage_path and validates RESOLVED_ADJUSTED cash amount", async () => {
    const calls = stubFetch((c) => {
      if (c.method === "GET" && c.url.includes("/admin/cod-discrepancies")) {
        return jsonResponse(discrepanciesResponse());
      }
      if (c.method === "POST" && c.url.includes(`/cod-discrepancies/${DISC_ID}/resolve`)) {
        return jsonResponse({
          discrepancy_id: DISC_ID,
          order_id: ORDER_ID,
          status: "RESOLVED_ADJUSTED",
          order_payment_status: "COD_COLLECTED",
          collected_cash_pkr: "150.00",
          admin_adjusted_cash_pkr: "150.00",
          resolved_by: "adm-1",
          resolved_at: "2026-12-01T15:00:00Z",
          audit_log_id: AUDIT_ID,
        });
      }
      return undefined;
    });
    const { container } = renderWithAuth(<CodDiscrepanciesPage />);
    await userEvent.click(await screen.findByRole("button", { name: /inspect sw-3003/i }));
    expect(container.innerHTML).not.toContain(SECRET_PATH);

    await userEvent.click(screen.getByRole("radio", { name: "RESOLVED_ADJUSTED" }));
    await userEvent.type(screen.getByLabelText(/resolution notes/i), "Verified receipt");
    await userEvent.click(screen.getByRole("button", { name: /submit resolution/i }));
    expect(await screen.findByText(/adjusted cash \(pkr\) is required/i)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);

    await userEvent.type(screen.getByLabelText(/adjusted cash \(pkr\)/i), "150");
    await userEvent.click(screen.getByRole("button", { name: /submit resolution/i }));
    await userEvent.click(await screen.findByRole("button", { name: /confirm resolution/i }));

    expect(await screen.findByText(AUDIT_ID)).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toEqual({
      verdict: "RESOLVED_ADJUSTED",
      admin_adjusted_cash_pkr: "150.00",
      notes: "Verified receipt",
    });
  });

  it("omits admin_adjusted_cash_pkr when RESOLVED_CONFIRMED is submitted", async () => {
    const calls = stubFetch((c) => {
      if (c.method === "GET" && c.url.includes("/admin/cod-discrepancies")) {
        return jsonResponse(discrepanciesResponse());
      }
      if (c.method === "POST" && c.url.includes(`/cod-discrepancies/${DISC_ID}/resolve`)) {
        return jsonResponse({
          discrepancy_id: DISC_ID,
          order_id: ORDER_ID,
          status: "RESOLVED_CONFIRMED",
          order_payment_status: "COD_COLLECTED",
          collected_cash_pkr: "200.00",
          admin_adjusted_cash_pkr: null,
          resolved_by: "adm-1",
          resolved_at: "2026-12-01T15:00:00Z",
          audit_log_id: AUDIT_ID,
        });
      }
      return undefined;
    });
    renderWithAuth(<CodDiscrepanciesPage />);
    await userEvent.click(await screen.findByRole("button", { name: /inspect sw-3003/i }));
    await userEvent.click(screen.getByRole("radio", { name: "RESOLVED_CONFIRMED" }));
    expect(screen.queryByLabelText(/adjusted cash \(pkr\)/i)).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/resolution notes/i), "Full cash confirmed");
    await userEvent.click(screen.getByRole("button", { name: /submit resolution/i }));
    await userEvent.click(await screen.findByRole("button", { name: /confirm resolution/i }));

    expect(await screen.findByText(AUDIT_ID)).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toEqual({
      verdict: "RESOLVED_CONFIRMED",
      notes: "Full cash confirmed",
    });
  });
});
