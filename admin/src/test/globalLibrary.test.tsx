import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GlobalLibraryPage } from "../pages/GlobalLibraryPage";
import { jsonResponse, renderWithAuth, stubFetch, type RecordedCall } from "./helpers";

const S1 = "11111111-1111-4111-8111-111111111111";
const S2 = "22222222-2222-4222-8222-222222222222";
const AUDIT = "99999999-9999-4999-8999-999999999999";

function suggestion(id: string, name: string, unit: string) {
  return {
    id,
    seller_id: "33333333-3333-4333-8333-333333333333",
    source_listing_id: null,
    suggested_marketplace_category_id: "44444444-4444-4444-8444-444444444444",
    suggested_name_en: name,
    suggested_name_ur: "نام",
    suggested_unit_type: unit,
    notes: "seller note",
    reference_image_path: "refs/x.jpg",
    status: "PENDING",
    approved_global_product_id: null,
    reviewed_by: null,
    review_notes: null,
    reviewed_at: null,
    created_at: "2026-12-01T00:00:00Z",
  };
}

function setup(post?: (c: RecordedCall) => Response | undefined) {
  const calls = stubFetch((c) => {
    if (c.method === "POST") return post?.(c);
    return jsonResponse({
      items: [suggestion(S1, "Dragon Fruit", "custom"), suggestion(S2, "Spinach", "bundle")],
      total: 2,
      limit: 30,
      offset: 0,
      has_more: false,
    });
  });
  renderWithAuth(<GlobalLibraryPage />);
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

describe("GlobalLibraryPage", () => {
  it("lists pending suggestions with PENDING filter and shows image path as text only", async () => {
    const calls = setup();
    expect(await screen.findByText(/Dragon Fruit/)).toBeInTheDocument();
    expect(screen.getByText(/Spinach/)).toBeInTheDocument();
    expect(calls[0].url).toContain("status=PENDING");
    expect(screen.getAllByText("refs/x.jpg").length).toBe(2);
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("blocks custom-unit APPROVE without a default unit", async () => {
    const calls = setup();
    const card = within(await screen.findByTestId(`suggestion-${S1}`));
    await userEvent.click(card.getByRole("radio", { name: "APPROVE" }));
    await userEvent.click(card.getByRole("button", { name: /submit decision/i }));
    expect(await card.findByText(/choose a default unit type/i)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
  });

  it("blocks REJECT without notes", async () => {
    const calls = setup();
    const card = within(await screen.findByTestId(`suggestion-${S2}`));
    await userEvent.click(card.getByRole("radio", { name: "REJECT" }));
    await userEvent.click(card.getByRole("button", { name: /submit decision/i }));
    expect(await card.findByText(/review notes are required/i)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
  });

  it("posts a valid custom APPROVE with unit, names and aliases", async () => {
    const calls = setup(() =>
      jsonResponse({
        suggestion_id: S1,
        status: "APPROVED",
        approved_global_product_id: "55555555-5555-4555-8555-555555555555",
        reviewed_by: "r",
        reviewed_at: "2026-12-02T00:00:00Z",
        audit_log_id: AUDIT,
      }),
    );
    const card = within(await screen.findByTestId(`suggestion-${S1}`));
    await userEvent.click(card.getByRole("radio", { name: "APPROVE" }));
    await userEvent.selectOptions(card.getByLabelText(/default unit type/i), "piece");
    await userEvent.type(card.getByLabelText(/canonical name \(english\)/i), "Dragon Fruit");
    await userEvent.type(card.getByLabelText(/roman urdu aliases/i), " dragon , pitaya ");
    await userEvent.click(card.getByRole("button", { name: /submit decision/i }));
    expect(await card.findByText(new RegExp(AUDIT))).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST");
    expect(post?.url).toContain(`/global-product-suggestions/${S1}/decision`);
    expect(post?.body).toEqual({
      decision: "APPROVE",
      default_unit_type: "piece",
      canonical_name_en: "Dragon Fruit",
      roman_urdu_aliases: "dragon, pitaya",
    });
  });

  it("displays a server error", async () => {
    setup(() =>
      jsonResponse({ error: { code: "CONFLICT", message: "Already decided", request_id: "r-9" } }, 409),
    );
    const card = within(await screen.findByTestId(`suggestion-${S2}`));
    await userEvent.click(card.getByRole("radio", { name: "REJECT" }));
    await userEvent.type(card.getByLabelText(/review notes/i), "duplicate");
    await userEvent.click(card.getByRole("button", { name: /submit decision/i }));
    const alert = await card.findByRole("alert");
    expect(within(alert).getByText("CONFLICT")).toBeInTheDocument();
    expect(within(alert).getByText(/already decided/i)).toBeInTheDocument();
  });
});
