import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AdminUsersPage } from "../pages/AdminUsersPage";
import { jsonResponse, renderWithAuth, stubFetch, type RecordedCall } from "./helpers";

const OPS_ID = "11111111-1111-4111-8111-111111111111";
const SUPER_ID = "22222222-2222-4222-8222-222222222222";
const REVOKED_ID = "33333333-3333-4333-8333-333333333333";
const AUDIT = "99999999-9999-4999-8999-999999999999";

afterEach(() => vi.unstubAllGlobals());

describe("AdminUsersPage", () => {
  it("lists admin users, shows revoke only on active operational_admin, and confirms revoke", async () => {
    const calls = stubFetch((c: RecordedCall) => {
      if (c.method === "GET") {
        return jsonResponse({
          items: [
            {
              user_id: SUPER_ID,
              email: "super@sabziwala.pk",
              full_name: "Bilal Super",
              role: "super_admin",
              is_active: true,
              granted_by: null,
              created_at: "2026-12-01T00:00:00Z",
              revoked_at: null,
              revoked_by: null,
            },
            {
              user_id: OPS_ID,
              email: "ops@sabziwala.pk",
              full_name: "Ayesha Ops",
              role: "operational_admin",
              is_active: true,
              granted_by: SUPER_ID,
              created_at: "2026-12-01T00:00:00Z",
              revoked_at: null,
              revoked_by: null,
            },
            {
              user_id: REVOKED_ID,
              email: "old@sabziwala.pk",
              full_name: "Old Ops",
              role: "operational_admin",
              is_active: false,
              granted_by: SUPER_ID,
              created_at: "2026-11-01T00:00:00Z",
              revoked_at: "2026-11-15T00:00:00Z",
              revoked_by: SUPER_ID,
            },
          ],
          total: 3,
          limit: 30,
          offset: 0,
          has_more: false,
        });
      }
      if (c.method === "DELETE") {
        return jsonResponse({
          user_id: OPS_ID,
          role: "operational_admin",
          revoked_at: "2026-12-02T00:00:00Z",
          revoked_by: SUPER_ID,
          audit_log_id: AUDIT,
        });
      }
      return undefined;
    });

    renderWithAuth(<AdminUsersPage />, { isSuperAdmin: true });
    expect(await screen.findByText("Ayesha Ops")).toBeInTheDocument();

    const superRow = screen.getByText("Bilal Super").closest("tr") as HTMLElement;
    expect(within(superRow).queryByRole("button", { name: /revoke/i })).not.toBeInTheDocument();

    const revokedRow = screen.getByText("Old Ops").closest("tr") as HTMLElement;
    expect(within(revokedRow).queryByRole("button", { name: /revoke/i })).not.toBeInTheDocument();

    const opsRow = screen.getByText("Ayesha Ops").closest("tr") as HTMLElement;
    await userEvent.click(within(opsRow).getByRole("button", { name: "Revoke" }));
    expect(calls.filter((c) => c.method === "DELETE")).toHaveLength(0);

    await userEvent.click(within(opsRow).getByRole("button", { name: "Confirm revoke" }));
    expect(await screen.findByText(new RegExp(AUDIT))).toBeInTheDocument();
    const deleteCalls = calls.filter((c) => c.method === "DELETE");
    expect(deleteCalls).toHaveLength(1);
    expect(deleteCalls[0].url).toContain(`/api/v1/admin/users/${OPS_ID}`);
  });

  it("validates and creates a new operational_admin", async () => {
    const calls = stubFetch((c: RecordedCall) => {
      if (c.method === "GET") {
        return jsonResponse({ items: [], total: 0, limit: 30, offset: 0, has_more: false });
      }
      if (c.method === "POST") {
        return jsonResponse(
          {
            user_id: OPS_ID,
            email: "newops@sabziwala.pk",
            full_name: "New Ops",
            role: "operational_admin",
            created_at: "2026-12-02T00:00:00Z",
            audit_log_id: AUDIT,
          },
          201,
        );
      }
      return undefined;
    });

    renderWithAuth(<AdminUsersPage />, { isSuperAdmin: true });
    await screen.findByText(/no admin accounts found/i);

    await userEvent.type(screen.getByLabelText("Email"), "newops@sabziwala.pk");
    await userEvent.type(screen.getByLabelText("Full name"), "New Ops");
    await userEvent.type(screen.getByLabelText(/temporary password/i), "StrongPass123");
    await userEvent.click(screen.getByRole("button", { name: /create operational admin/i }));

    expect(await screen.findByText(new RegExp(AUDIT))).toBeInTheDocument();
    const postCalls = calls.filter((c) => c.method === "POST");
    expect(postCalls).toHaveLength(1);
    expect(postCalls[0].url).toContain("/api/v1/admin/users");
    expect(postCalls[0].body).toEqual({
      email: "newops@sabziwala.pk",
      password: "StrongPass123",
      full_name: "New Ops",
    });
  });
});
