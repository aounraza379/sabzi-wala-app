import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FailedHandoversPage } from "../pages/FailedHandoversPage";
import { jsonResponse, renderWithAuth, stubFetch } from "./helpers";

const ORDER_ID = "11111111-1111-4111-8111-111111111111";
const CUSTOMER_ID = "22222222-2222-4222-8222-222222222222";
const AUDIT_ID = "33333333-3333-4333-8333-333333333333";
const SECRET_IMAGE_PATH = "dispute-evidence/secret-handover/door.jpg";

function pendingResponse(signedUrl: string | null = "https://signed.example/door.jpg") {
  return {
    items: [
      {
        order_id: ORDER_ID,
        order_number: "SW-4004",
        customer_id: CUSTOMER_ID,
        seller_id: "44444444-4444-4444-8444-444444444444",
        fulfilment_type: "SELLER_DELIVERY",
        total_cod_due_pkr: "500.00",
        failed_handover_at: "2026-12-01T16:00:00Z",
        failed_handover_reason: "CUSTOMER_UNREACHABLE",
        failed_handover_evidence_note: "Called 3 times at gate",
        failed_handover_image_path: SECRET_IMAGE_PATH,
        failed_handover_image_signed_url: signedUrl,
        failed_handover_admin_status: "PENDING_REVIEW",
        created_at: "2026-12-01T15:00:00Z",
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

describe("FailedHandoversPage", () => {
  it("renders signed handover image without ever rendering failed_handover_image_path", async () => {
    const calls = stubFetch((c) => {
      if (c.url.includes("/admin/failed-handovers/pending")) {
        return jsonResponse(pendingResponse());
      }
      return undefined;
    });
    const { container } = renderWithAuth(<FailedHandoversPage />);
    await userEvent.click(await screen.findByRole("button", { name: /review sw-4004/i }));

    expect(await screen.findByRole("img")).toHaveAttribute(
      "src",
      "https://signed.example/door.jpg",
    );
    expect(screen.getByText(/Link expires in 5:00/i)).toBeInTheDocument();
    expect(container.innerHTML).not.toContain(SECRET_IMAGE_PATH);

    await userEvent.click(screen.getByRole("button", { name: /refresh links/i }));
    await waitFor(() => expect(calls.length).toBeGreaterThanOrEqual(2));
  });

  it("verifies failed handover and displays rolling 30d count and review flag", async () => {
    const calls = stubFetch((c) => {
      if (c.method === "GET" && c.url.includes("/admin/failed-handovers/pending")) {
        return jsonResponse(pendingResponse(null));
      }
      if (c.method === "POST" && c.url.includes(`/admin/failed-handovers/${ORDER_ID}/verify`)) {
        return jsonResponse({
          order_id: ORDER_ID,
          customer_id: CUSTOMER_ID,
          failed_handover_admin_status: "VERIFIED_CUSTOMER_CAUSED",
          rolling_30d_verified_count: 3,
          failed_handover_review_needed: true,
          verified_by: "adm-1",
          verified_at: "2026-12-01T17:00:00Z",
          audit_log_id: AUDIT_ID,
        });
      }
      return undefined;
    });
    renderWithAuth(<FailedHandoversPage />);
    await userEvent.click(await screen.findByRole("button", { name: /review sw-4004/i }));
    expect(await screen.findByText(/evidence image unavailable/i)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("radio", { name: "VERIFIED_CUSTOMER_CAUSED" }));
    await userEvent.type(screen.getByLabelText(/notes/i), "Confirmed with rider");
    await userEvent.click(screen.getByRole("button", { name: /submit verification/i }));
    await userEvent.click(await screen.findByRole("button", { name: /confirm verification/i }));

    expect(await screen.findByText(AUDIT_ID)).toBeInTheDocument();
    expect(screen.getByText(/Rolling 30d verified count: 3/i)).toBeInTheDocument();
    expect(screen.getByText(/Review needed: Yes/i)).toBeInTheDocument();

    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toEqual({
      verdict: "VERIFIED_CUSTOMER_CAUSED",
      notes: "Confirmed with rider",
    });
  });

  it("displays server error on 403", async () => {
    stubFetch((c) => {
      if (c.method === "GET" && c.url.includes("/admin/failed-handovers/pending")) {
        return jsonResponse(pendingResponse());
      }
      if (c.method === "POST") {
        return jsonResponse(
          { error: { code: "FORBIDDEN_ROLE", message: "forbidden", request_id: "req-fh" } },
          403,
        );
      }
      return undefined;
    });
    renderWithAuth(<FailedHandoversPage />);
    await userEvent.click(await screen.findByRole("button", { name: /review sw-4004/i }));
    await userEvent.click(screen.getByRole("radio", { name: "DISMISSED" }));
    await userEvent.click(screen.getByRole("button", { name: /submit verification/i }));
    await userEvent.click(await screen.findByRole("button", { name: /confirm verification/i }));

    expect(await screen.findByText(/FORBIDDEN_ROLE/i)).toBeInTheDocument();
  });
});
