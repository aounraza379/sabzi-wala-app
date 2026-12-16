import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuditLogsPage } from "../pages/AuditLogsPage";
import { jsonResponse, renderWithAuth, stubFetch, type RecordedCall } from "./helpers";

const ADMIN_ID = "11111111-1111-4111-8111-111111111111";
const LOG_ID = "99999999-9999-4999-8999-999999999999";

afterEach(() => vi.unstubAllGlobals());

describe("AuditLogsPage", () => {
  it("validates admin_user_id UUID filter, fetches with filters, and expands JSON snapshots", async () => {
    const calls = stubFetch(() =>
      jsonResponse({
        items: [
          {
            id: LOG_ID,
            admin_user_id: ADMIN_ID,
            admin_role: "super_admin",
            action_type: "PLATFORM_SETTINGS_UPDATED",
            target_entity_type: "platform_settings",
            target_entity_id: null,
            before_json: { default_commission_rate_bps: 250 },
            after_json: { default_commission_rate_bps: 300 },
            reason: "quarterly adjustment",
            created_at: "2026-12-02T00:00:00Z",
          },
        ],
        total: 1,
        limit: 30,
        offset: 0,
        has_more: false,
      }),
    );

    renderWithAuth(<AuditLogsPage />, { isSuperAdmin: true });
    expect(await screen.findByText("PLATFORM_SETTINGS_UPDATED")).toBeInTheDocument();

    // Expand JSON snapshot
    await userEvent.click(screen.getByRole("button", { name: /inspect json/i }));
    expect(screen.getByText(/"default_commission_rate_bps": 250/)).toBeInTheDocument();
    expect(screen.getByText(/"default_commission_rate_bps": 300/)).toBeInTheDocument();

    // Invalid UUID filter blocks fetch
    await userEvent.type(screen.getByLabelText(/admin user id/i), "not-a-uuid");
    await userEvent.click(screen.getByRole("button", { name: /apply filters/i }));
    expect(await screen.findByText(/must be a valid uuid/i)).toBeInTheDocument();
    expect(calls).toHaveLength(1);

    // Valid filter triggers fetch
    await userEvent.clear(screen.getByLabelText(/admin user id/i));
    await userEvent.type(screen.getByLabelText(/admin user id/i), ADMIN_ID);
    await userEvent.type(screen.getByLabelText(/action type/i), "PLATFORM_SETTINGS_UPDATED");
    await userEvent.click(screen.getByRole("button", { name: /apply filters/i }));

    expect(calls).toHaveLength(2);
    const secondCall: RecordedCall = calls[1];
    expect(secondCall.url).toContain("action_type=PLATFORM_SETTINGS_UPDATED");
    expect(secondCall.url).toContain(`admin_user_id=${ADMIN_ID}`);
    expect(secondCall.url).toContain("limit=30");
  });
});
