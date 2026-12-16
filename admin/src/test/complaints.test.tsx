import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ComplaintsPage } from "../pages/ComplaintsPage";
import { jsonResponse, renderWithAuth, stubFetch } from "./helpers";

const COMPLAINT_ID = "11111111-1111-4111-8111-111111111111";
const ORDER_ID = "22222222-2222-4222-8222-222222222222";
const AUDIT_ID = "33333333-3333-4333-8333-333333333333";
const SECRET_STORAGE_PATH = "dispute-evidence/secret-internal-path/photo.jpg";

function complaintsResponse(signedUrl: string | null = "https://signed.example/ev.jpg") {
  return {
    items: [
      {
        id: COMPLAINT_ID,
        order_id: ORDER_ID,
        order_number: "SW-2002",
        order_status: "DELIVERED_PENDING_CONFIRM",
        total_cod_due_pkr: "320.00",
        customer_id: "44444444-4444-4444-8444-444444444444",
        seller_id: "55555555-5555-4555-8555-555555555555",
        complaint_type: "DAMAGED_GOODS",
        description: "Tomatoes were crushed",
        seller_response: "Packed fresh",
        status: "OPEN",
        admin_verdict_notes: null,
        resolved_by: null,
        resolved_at: null,
        created_at: "2026-12-01T12:00:00Z",
        evidence_files: [
          {
            id: "ev-1",
            uploaded_by: "44444444-4444-4444-8444-444444444444",
            storage_path: SECRET_STORAGE_PATH,
            mime_type: "image/jpeg",
            file_size_bytes: 2048,
            signed_url: signedUrl,
            expires_in_seconds: 300,
            created_at: "2026-12-01T12:01:00Z",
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
  vi.useRealTimers();
});

describe("ComplaintsPage", () => {
  it("exposes exact DB/API status filter options and filters requests", async () => {
    const calls = stubFetch((c) => {
      if (c.url.includes("/admin/complaints")) return jsonResponse(complaintsResponse());
      return undefined;
    });
    renderWithAuth(<ComplaintsPage />);
    const select = await screen.findByLabelText("Status");
    const optionValues = Array.from((select as HTMLSelectElement).options).map((o) => o.value);
    expect(optionValues).toEqual([
      "",
      "OPEN",
      "UNDER_ADMIN_REVIEW",
      "RESOLVED_DISMISSED",
      "RESOLVED_SELLER_REMEDY",
      "RESOLVED_SELLER_HOLD",
    ]);

    await userEvent.selectOptions(select, "UNDER_ADMIN_REVIEW");
    await waitFor(() =>
      expect(calls.some((c) => c.url.includes("status=UNDER_ADMIN_REVIEW"))).toBe(true),
    );
  });

  it("renders evidence metadata and signed preview without ever rendering storage_path", async () => {
    const calls = stubFetch((c) => {
      if (c.url.includes("/admin/complaints")) return jsonResponse(complaintsResponse());
      return undefined;
    });
    const { container } = renderWithAuth(<ComplaintsPage />);
    await userEvent.click(await screen.findByRole("button", { name: /inspect sw-2002/i }));

    expect(await screen.findByText(/image\/jpeg · 2048 bytes/i)).toBeInTheDocument();
    expect(screen.getByText(/Link expires in 5:00/i)).toBeInTheDocument();
    expect(screen.getByRole("img")).toHaveAttribute("src", "https://signed.example/ev.jpg");
    expect(container.innerHTML).not.toContain(SECRET_STORAGE_PATH);

    await userEvent.click(screen.getByRole("button", { name: /refresh links/i }));
    await waitFor(() => expect(calls.filter((c) => c.method === "GET").length).toBeGreaterThanOrEqual(2));
  });

  it("shows Links expired when countdown reaches 0", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    stubFetch((c) => {
      if (c.url.includes("/admin/complaints")) return jsonResponse(complaintsResponse());
      return undefined;
    });
    renderWithAuth(<ComplaintsPage />);
    const btn = await screen.findByRole("button", { name: /inspect sw-2002/i });
    await userEvent.click(btn);
    expect(await screen.findByText(/Link expires in 5:00/i)).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(300 * 1000);
    });
    expect(screen.getByText("Links expired")).toBeInTheDocument();
  });

  it("validates notes and posts complaint resolution with formal warning", async () => {
    const calls = stubFetch((c) => {
      if (c.method === "GET" && c.url.includes("/admin/complaints")) {
        return jsonResponse(complaintsResponse());
      }
      if (c.method === "POST" && c.url.includes(`/complaints/${COMPLAINT_ID}/resolve`)) {
        return jsonResponse({
          complaint_id: COMPLAINT_ID,
          order_id: ORDER_ID,
          status: "RESOLVED_SELLER_HOLD",
          order_complaint_open: false,
          seller_verification_status: "ON_HOLD",
          moderation_action_id: "mod-1",
          resolved_by: "adm-1",
          resolved_at: "2026-12-01T13:00:00Z",
          audit_log_id: AUDIT_ID,
        });
      }
      return undefined;
    });
    renderWithAuth(<ComplaintsPage />);
    await userEvent.click(await screen.findByRole("button", { name: /inspect sw-2002/i }));
    await userEvent.click(screen.getByRole("radio", { name: "RESOLVED_SELLER_HOLD" }));
    await userEvent.click(screen.getByRole("button", { name: /submit resolution/i }));
    expect(await screen.findByText(/notes are required/i)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);

    await userEvent.type(screen.getByLabelText(/resolution notes/i), "Seller at fault");
    await userEvent.click(screen.getByLabelText(/issue formal warning/i));
    await userEvent.click(screen.getByRole("button", { name: /submit resolution/i }));
    await userEvent.click(await screen.findByRole("button", { name: /confirm resolution/i }));

    expect(await screen.findByText(AUDIT_ID)).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toEqual({
      verdict: "RESOLVED_SELLER_HOLD",
      notes: "Seller at fault",
      issue_formal_warning: true,
    });
  });
});
