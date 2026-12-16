import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import type { Session, SupabaseClient } from "@supabase/supabase-js";
import { describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../auth/AuthContext";
import { ApiRequestError } from "../lib/api";
import type { AuthMeResponse } from "../types/auth";

function makeSession(overrides: Partial<Session> = {}): Session {
  return {
    access_token: "test-jwt-token",
    refresh_token: "test-refresh-token",
    expires_in: 3600,
    token_type: "bearer",
    user: {
      id: "11111111-1111-4111-8111-111111111111",
      aud: "authenticated",
      role: "authenticated",
      email: "user@sabziwala.pk",
      app_metadata: { role: "super_admin", roles: ["super_admin"] },
      user_metadata: { role: "super_admin", roles: ["super_admin"] },
      created_at: "2026-01-01T00:00:00Z",
    },
    ...overrides,
  } as Session;
}

function makeMe(overrides: Partial<AuthMeResponse> = {}): AuthMeResponse {
  return {
    user_id: "11111111-1111-4111-8111-111111111111",
    full_name: "Test Admin",
    email: "admin@sabziwala.pk",
    contact_phone: null,
    preferred_language: "en",
    roles: ["operational_admin"],
    seller_status: "none",
    seller_id: null,
    is_restricted: false,
    restriction_until: null,
    is_banned: false,
    ...overrides,
  };
}

function makeMockSupabase(session: Session | null, signOutSpy = vi.fn().mockResolvedValue({ error: null })) {
  return {
    auth: {
      getSession: vi.fn().mockResolvedValue({ data: { session }, error: null }),
      onAuthStateChange: vi.fn().mockReturnValue({
        data: { subscription: { unsubscribe: vi.fn() } },
      }),
      signInWithPassword: vi.fn(),
      signOut: signOutSpy,
    },
  } as unknown as SupabaseClient;
}

function renderAppAt(
  initialPath: string,
  options: {
    session: Session | null;
    fetchMeImpl: (token: string, sessionLogin?: boolean) => Promise<AuthMeResponse>;
    signOutSpy?: ReturnType<typeof vi.fn>;
  },
) {
  const supabaseMock = makeMockSupabase(options.session, options.signOutSpy);
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <AuthProvider supabaseClient={supabaseMock} fetchMeImpl={options.fetchMeImpl}>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("Admin auth & role gating", () => {
  it("redirects unauthenticated visitors to /login", async () => {
    const fetchMe = vi.fn();
    renderAppAt("/", { session: null, fetchMeImpl: fetchMe });

    expect(
      await screen.findByRole("heading", { name: /sign in to admin console/i }),
    ).toBeInTheDocument();
    expect(fetchMe).not.toHaveBeenCalled();
  });

  it("operational_admin sees Overview + M13/M14 nav only, Operational Admin badge, and Super Admin items are hidden", async () => {
    const fetchMe = vi.fn().mockResolvedValue(
      makeMe({
        full_name: "Aisha Ops",
        email: "ops@sabziwala.pk",
        roles: ["operational_admin"],
      }),
    );

    renderAppAt("/", { session: makeSession(), fetchMeImpl: fetchMe });

    expect(await screen.findByRole("heading", { name: /admin dashboard/i })).toBeInTheDocument();
    expect(screen.getAllByText("Operational Admin").length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText("Super Admin")).not.toBeInTheDocument();

    // Shared M13/M14 nav items visible
    expect(screen.getByRole("link", { name: "Dashboard" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Seller Verification" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Global Library" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Prep-Cancel Escalations" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Complaints" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "COD Discrepancies" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Failed Handovers" })).toBeInTheDocument();

    // M15 Super Admin nav items hidden
    expect(screen.queryByRole("link", { name: "Admin Users" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Platform Settings" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Cities / Areas / Categories" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Audit Logs" })).not.toBeInTheDocument();
  });

  it.each(["/admin-users", "/platform-settings", "/taxonomy", "/audit-logs"])(
    "operational_admin direct navigation to %s is blocked",
    async (restrictedPath) => {
      const fetchMe = vi.fn().mockResolvedValue(makeMe({ roles: ["operational_admin"] }));

      renderAppAt(restrictedPath, { session: makeSession(), fetchMeImpl: fetchMe });

      expect(
        await screen.findByRole("heading", { name: /super admin access required/i }),
      ).toBeInTheDocument();
      expect(screen.getByRole("link", { name: /back to dashboard/i })).toHaveAttribute("href", "/");
    },
  );

  it("super_admin sees both M13/M14 and M15 nav items, Super Admin badge, and can view Super Admin routes", async () => {
    const fetchMe = vi.fn().mockResolvedValue(
      makeMe({
        full_name: "Bilal Super",
        email: "super@sabziwala.pk",
        roles: ["operational_admin", "super_admin"],
      }),
    );

    renderAppAt("/platform-settings", { session: makeSession(), fetchMeImpl: fetchMe });

    expect(
      await screen.findByRole("heading", { name: "Platform Settings" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("Super Admin").length).toBeGreaterThanOrEqual(1);

    // M13/M14 items visible
    expect(screen.getByRole("link", { name: "Seller Verification" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "COD Discrepancies" })).toBeInTheDocument();

    // M15 items visible
    expect(screen.getByRole("link", { name: "Admin Users" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Platform Settings" })).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Cities / Areas / Categories" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Audit Logs" })).toBeInTheDocument();
  });

  it("denies access when /api/v1/auth/me returns non-admin roles even if JWT user_metadata claims super_admin", async () => {
    const signOutSpy = vi.fn().mockResolvedValue({ error: null });
    const fetchMe = vi.fn().mockResolvedValue(
      makeMe({
        email: "customer@sabziwala.pk",
        roles: ["customer", "seller"],
      }),
    );

    // makeSession() deliberately has user_metadata: { role: "super_admin", roles: ["super_admin"] }
    renderAppAt("/", {
      session: makeSession(),
      fetchMeImpl: fetchMe,
      signOutSpy,
    });

    expect(await screen.findByRole("heading", { name: /access denied/i })).toBeInTheDocument();
    expect(screen.getByText(/does not have an active admin role/i)).toBeInTheDocument();

    const signOutBtn = screen.getByRole("button", { name: /sign out/i });
    await userEvent.click(signOutBtn);
    await waitFor(() => expect(signOutSpy).toHaveBeenCalledTimes(1));
  });

  it("denies access when /api/v1/auth/me reports is_banned: true", async () => {
    const fetchMe = vi.fn().mockResolvedValue(
      makeMe({
        roles: ["super_admin"],
        is_banned: true,
      }),
    );

    renderAppAt("/", { session: makeSession(), fetchMeImpl: fetchMe });

    expect(await screen.findByRole("heading", { name: /access denied/i })).toBeInTheDocument();
    expect(screen.getByText(/banned/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /sign out/i })).toBeInTheDocument();
  });

  it("denies access when /api/v1/auth/me returns 403 ACCOUNT_BANNED", async () => {
    const fetchMe = vi.fn().mockRejectedValue(
      new ApiRequestError({
        status: 403,
        code: "ACCOUNT_BANNED",
        message: "Account is permanently banned.",
        requestId: "req-999",
      }),
    );

    renderAppAt("/", { session: makeSession(), fetchMeImpl: fetchMe });

    expect(await screen.findByRole("heading", { name: /access denied/i })).toBeInTheDocument();
    expect(screen.getByText(/account is permanently banned/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /sign out/i })).toBeInTheDocument();
  });
});

describe("Admin auth gating - M13 additions", () => {
  it("denies access for is_restricted: true even for super_admin", async () => {
    const fetchMe = vi.fn().mockResolvedValue(
      makeMe({ roles: ["super_admin"], is_restricted: true }),
    );

    renderAppAt("/", { session: makeSession(), fetchMeImpl: fetchMe });

    expect(await screen.findByRole("heading", { name: /access denied/i })).toBeInTheDocument();
    expect(screen.getByText(/restricted/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /sign out/i })).toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("operational_admin sees the moderation nav link, reaches /moderation, and sees no super-admin items", async () => {
    const fetchMe = vi.fn().mockResolvedValue(makeMe({ roles: ["operational_admin"] }));

    renderAppAt("/moderation", { session: makeSession(), fetchMeImpl: fetchMe });

    expect(
      await screen.findByRole("heading", { name: "Listing & Review Moderation" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Listing & Review Moderation" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Admin Users" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Platform Settings" })).not.toBeInTheDocument();
  });

  it.each([
    ["/escalations", "Prep-Cancel Escalations"],
    ["/complaints", "Complaints"],
    ["/cod-discrepancies", "COD Discrepancies"],
    ["/failed-handovers", "Failed Handovers"],
  ])("operational_admin can reach live M14 route %s", async (path, title) => {
    const fetchMe = vi.fn().mockResolvedValue(makeMe({ roles: ["operational_admin"] }));

    renderAppAt(path, { session: makeSession(), fetchMeImpl: fetchMe });

    expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
    expect(screen.queryByText(/will be wired to the live backend admin endpoints/i)).not.toBeInTheDocument();
  });

  it.each([
    ["/admin-users", "Admin Users"],
    ["/platform-settings", "Platform Settings"],
    ["/taxonomy", "Cities / Areas / Categories"],
    ["/audit-logs", "Audit Logs"],
  ])("super_admin can reach live M15 route %s", async (path, title) => {
    const fetchMe = vi.fn().mockResolvedValue(makeMe({ roles: ["super_admin"] }));

    renderAppAt(path, { session: makeSession(), fetchMeImpl: fetchMe });

    expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
    expect(
      screen.queryByText(/will be wired to the live backend admin endpoints/i),
    ).not.toBeInTheDocument();
  });
});
