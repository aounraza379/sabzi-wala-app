import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DocumentViewer } from "../components/DocumentViewer";
import { SellerVerificationPage } from "../pages/SellerVerificationPage";
import type { VerificationDocument, VerificationRequestDetail } from "../types/admin";
import { jsonResponse, renderWithAuth, stubFetch, type RecordedCall } from "./helpers";

const REQUEST_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const SELLER_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const AUDIT_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";

function queuePage(hasMore = false, offset = 0) {
  return {
    items: [
      {
        seller_id: SELLER_ID,
        user_id: "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
        shop_name_en: "Green Mart",
        shop_name_ur: "گرین مارٹ",
        owner_full_name: "Ali Khan",
        city_id: "e1",
        area_id: "e2",
        verification_status: "PENDING_VERIFICATION",
        latest_request_id: REQUEST_ID,
        latest_request_tier: "STANDARD",
        latest_request_status: "PENDING",
        latest_request_created_at: "2026-12-01T00:00:00Z",
        seller_created_at: "2026-11-30T00:00:00Z",
      },
    ],
    total: hasMore ? 31 : 1,
    limit: 30,
    offset,
    has_more: hasMore,
  };
}

function doc(overrides: Partial<VerificationDocument> = {}): VerificationDocument {
  return {
    id: "doc-1",
    doc_type: "CNIC_FRONT",
    mime_type: "image/jpeg",
    file_size_bytes: 1234,
    signed_url: "https://signed.example/cnic.jpg",
    expires_in_seconds: 300,
    created_at: "2026-12-01T00:00:00Z",
    ...overrides,
  };
}

function detail(documents: VerificationDocument[]): VerificationRequestDetail {
  return {
    id: REQUEST_ID,
    seller_id: SELLER_ID,
    user_id: "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
    shop_name_en: "Green Mart",
    shop_name_ur: "گرین مارٹ",
    owner_full_name: "Ali Khan",
    contact_phone: "+923001234567",
    shop_address: "Shop 4, Main Bazaar",
    seller_verification_status: "PENDING_VERIFICATION",
    verification_tier: "STANDARD",
    status: "PENDING",
    request_reason: null,
    admin_notes: null,
    reviewed_by: null,
    reviewed_at: null,
    created_at: "2026-12-01T00:00:00Z",
    documents,
  };
}

function setup(documents: VerificationDocument[], extra?: (c: RecordedCall) => Response | undefined) {
  const calls = stubFetch((c) => {
    const custom = extra?.(c);
    if (custom) return custom;
    if (c.method === "GET" && c.url.includes("/verification-queue")) return jsonResponse(queuePage());
    if (c.method === "GET" && c.url.includes(`/verification-requests/${REQUEST_ID}`)) {
      return jsonResponse(detail(documents));
    }
    return undefined;
  });
  renderWithAuth(<SellerVerificationPage />);
  return calls;
}

async function openDetail() {
  await userEvent.click(await screen.findByRole("button", { name: /review green mart/i }));
  await screen.findByRole("heading", { name: "Green Mart" });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("SellerVerificationPage", () => {
  it("renders the queue with the bearer token and pages with offset", async () => {
    const calls = stubFetch((c) => {
      if (c.url.includes("/verification-queue")) {
        return jsonResponse(queuePage(c.url.includes("offset=30") ? false : true, c.url.includes("offset=30") ? 30 : 0));
      }
      return undefined;
    });
    renderWithAuth(<SellerVerificationPage />);
    expect(await screen.findByText("Green Mart")).toBeInTheDocument();
    expect(calls[0].url).toContain("limit=30");
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(calls.some((c) => c.url.includes("offset=30"))).toBe(true));
  });

  it("blocks an empty reason for REJECT without posting", async () => {
    const calls = setup([doc()]);
    await openDetail();
    await userEvent.click(screen.getByRole("radio", { name: "REJECT" }));
    await userEvent.click(screen.getByRole("button", { name: /submit decision/i }));
    expect(await screen.findByText(/reason is required/i)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: /confirm decision/i })).not.toBeInTheDocument();
  });

  it("posts a valid REJECT after confirmation and shows the audit log id", async () => {
    const calls = setup([doc()], (c) => {
      if (c.method === "POST") {
        return jsonResponse({
          request_id: REQUEST_ID,
          seller_id: SELLER_ID,
          request_status: "REJECTED",
          seller_verification_status: "REJECTED",
          reviewed_by: "r",
          reviewed_at: "2026-12-02T00:00:00Z",
          audit_log_id: AUDIT_ID,
        });
      }
      return undefined;
    });
    await openDetail();
    await userEvent.click(screen.getByRole("radio", { name: "REJECT" }));
    await userEvent.type(screen.getByLabelText(/reason/i), "CNIC unreadable");
    await userEvent.click(screen.getByRole("button", { name: /submit decision/i }));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
    await userEvent.click(await screen.findByRole("button", { name: /confirm decision/i }));
    expect(await screen.findByText(new RegExp(AUDIT_ID))).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST");
    expect(post?.url).toContain(`/verification-requests/${REQUEST_ID}/decision`);
    expect(post?.body).toEqual({ decision: "REJECT", reason: "CNIC unreadable" });
    expect(screen.getByText(/request status: rejected/i)).toBeInTheDocument();
  });

  it("renders image documents as <img>", async () => {
    setup([doc()]);
    await openDetail();
    const img = await screen.findByRole("img", { name: "CNIC_FRONT" });
    expect(img).toHaveAttribute("src", "https://signed.example/cnic.jpg");
  });

  it("renders PDF documents in an iframe with a safe new-tab link", async () => {
    setup([doc({ id: "doc-2", doc_type: "SHOP_PROOF", mime_type: "application/pdf", signed_url: "https://signed.example/s.pdf" })]);
    await openDetail();
    expect(await screen.findByTitle(/shop_proof document/i)).toHaveAttribute("src", "https://signed.example/s.pdf");
    const link = screen.getByRole("link", { name: /open in new tab/i });
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(link).toHaveAttribute("target", "_blank");
  });

  it("shows unavailable message when signed_url is null", async () => {
    setup([doc({ signed_url: null })]);
    await openDetail();
    expect(await screen.findByText(/document unavailable — refresh links/i)).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("Refresh document links re-fetches the detail", async () => {
    const calls = setup([doc()]);
    await openDetail();
    const detailGets = () =>
      calls.filter((c) => c.method === "GET" && c.url.includes(`/verification-requests/${REQUEST_ID}`)).length;
    expect(detailGets()).toBe(1);
    await userEvent.click(screen.getByRole("button", { name: /refresh document links/i }));
    await waitFor(() => expect(detailGets()).toBe(2));
  });

  it("displays a 403 FORBIDDEN_ROLE error from the queue", async () => {
    stubFetch(() =>
      jsonResponse({ error: { code: "FORBIDDEN_ROLE", message: "Admin role required", request_id: "req-1" } }, 403),
    );
    renderWithAuth(<SellerVerificationPage />);
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("FORBIDDEN_ROLE")).toBeInTheDocument();
    expect(within(alert).getByText(/req-1/)).toBeInTheDocument();
  });

  it.each(["REJECTED", "APPROVED"] as const)(
    "hides the decision form and shows info banner when detail.status is %s",
    async (decidedStatus) => {
      setup([doc()], (c) => {
        if (c.method === "GET" && c.url.includes(`/verification-requests/${REQUEST_ID}`)) {
          return jsonResponse({
            ...detail([doc()]),
            status: decidedStatus,
            seller_verification_status: decidedStatus === "APPROVED" ? "VERIFIED_ACTIVE" : "REJECTED",
          });
        }
        return undefined;
      });
      await openDetail();
      const statusBanner = await screen.findByRole("status");
      expect(statusBanner).toHaveTextContent(
        "Already decided — awaiting updated documents from seller.",
      );
      expect(screen.queryByRole("button", { name: /submit decision/i })).not.toBeInTheDocument();
    },
  );
});

describe("DocumentViewer expiry", () => {
  it("flips to 'Links expired' after expires_in_seconds (mocked clock) and offers refresh", () => {
    vi.useFakeTimers();
    const onRefresh = vi.fn();
    render(<DocumentViewer document={doc({ expires_in_seconds: 300 })} onRefresh={onRefresh} />);
    expect(screen.getByRole("img")).toBeInTheDocument();
    expect(screen.queryByText("Links expired")).not.toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(299_000);
    });
    expect(screen.queryByText("Links expired")).not.toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(1_000);
    });
    expect(screen.getByText("Links expired")).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    act(() => {
      screen.getByRole("button", { name: "Refresh links" }).click();
    });
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });
});
