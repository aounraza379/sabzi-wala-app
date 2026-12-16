import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EscalationsPage } from "../pages/EscalationsPage";
import { jsonResponse, renderWithAuth, stubFetch } from "./helpers";

const ORDER_ID = "11111111-1111-4111-8111-111111111111";
const AUDIT_ID = "22222222-2222-4222-8222-222222222222";

function escalationsPage(hasMore = false, offset = 0) {
  return {
    items: [
      {
        order_id: ORDER_ID,
        order_number: "SW-1001",
        customer_id: "33333333-3333-4333-8333-333333333333",
        seller_id: "44444444-4444-4444-8444-444444444444",
        fulfilment_type: "SELLER_DELIVERY",
        order_status: "ADMIN_ESCALATED",
        prep_cancel_origin_state: "PREPARING",
        prep_cancel_requested_at: "2026-12-01T10:00:00Z",
        total_cod_due_pkr: "450.00",
        sla_deadline_at: "2026-12-01T10:20:00Z",
        created_at: "2026-12-01T09:50:00Z",
      },
    ],
    total: hasMore ? 31 : 1,
    limit: 30,
    offset,
    has_more: hasMore,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("EscalationsPage", () => {
  it("lists escalated orders and pages with offset", async () => {
    const calls = stubFetch((c) => {
      if (c.url.includes("/orders/escalations")) {
        return jsonResponse(
          escalationsPage(!c.url.includes("offset=30"), c.url.includes("offset=30") ? 30 : 0),
        );
      }
      return undefined;
    });
    renderWithAuth(<EscalationsPage />);
    expect(await screen.findByText("SW-1001")).toBeInTheDocument();
    expect(calls[0].url).toContain("limit=30");
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(calls.some((c) => c.url.includes("offset=30"))).toBe(true));
  });

  it("blocks empty reason without posting", async () => {
    const calls = stubFetch((c) => {
      if (c.url.includes("/orders/escalations")) return jsonResponse(escalationsPage());
      return undefined;
    });
    renderWithAuth(<EscalationsPage />);
    await userEvent.click(await screen.findByRole("button", { name: /review sw-1001/i }));
    await userEvent.click(screen.getByRole("radio", { name: "APPROVE_CANCEL" }));
    await userEvent.click(screen.getByRole("button", { name: /submit resolution/i }));
    expect(await screen.findByText(/reason is required/i)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
  });

  it("resolves escalation after confirmation and displays audit log id", async () => {
    const calls = stubFetch((c) => {
      if (c.method === "GET" && c.url.includes("/orders/escalations")) {
        return jsonResponse(escalationsPage());
      }
      if (c.method === "POST" && c.url.includes(`/orders/${ORDER_ID}/prep-cancel/resolve`)) {
        return jsonResponse({
          order_id: ORDER_ID,
          order_status: "CANCELLED",
          payment_status: "CANCELLED",
          delivery_status: "CANCELLED",
          cancellation_reason_code: "CUS_PREP_CANCEL_APPROVED",
          stock_restored: true,
          paused_seconds_added: 0,
          audit_log_id: AUDIT_ID,
        });
      }
      return undefined;
    });
    renderWithAuth(<EscalationsPage />);
    await userEvent.click(await screen.findByRole("button", { name: /review sw-1001/i }));
    await userEvent.click(screen.getByRole("radio", { name: "APPROVE_CANCEL" }));
    await userEvent.type(screen.getByLabelText(/reason/i), "Customer requested early");
    await userEvent.click(screen.getByRole("button", { name: /submit resolution/i }));
    await userEvent.click(await screen.findByRole("button", { name: /confirm resolution/i }));

    expect(await screen.findByText(AUDIT_ID)).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toEqual({ decision: "APPROVE_CANCEL", reason: "Customer requested early" });
  });

  it("displays server error on 409 conflict", async () => {
    stubFetch((c) => {
      if (c.method === "GET" && c.url.includes("/orders/escalations")) {
        return jsonResponse(escalationsPage());
      }
      if (c.method === "POST") {
        return jsonResponse(
          { error: { code: "INVALID_STATE_TRANSITION", message: "Already resolved", request_id: "req-9" } },
          409,
        );
      }
      return undefined;
    });
    renderWithAuth(<EscalationsPage />);
    await userEvent.click(await screen.findByRole("button", { name: /review sw-1001/i }));
    await userEvent.click(screen.getByRole("radio", { name: "DENY_CANCEL" }));
    await userEvent.type(screen.getByLabelText(/reason/i), "Already packed");
    await userEvent.click(screen.getByRole("button", { name: /submit resolution/i }));
    await userEvent.click(await screen.findByRole("button", { name: /confirm resolution/i }));

    expect(await screen.findByText(/INVALID_STATE_TRANSITION/i)).toBeInTheDocument();
    expect(screen.getByText(/req-9/)).toBeInTheDocument();
  });
});
