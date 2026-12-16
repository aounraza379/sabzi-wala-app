import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Session, SupabaseClient } from "@supabase/supabase-js";
import { describe, expect, it, vi } from "vitest";
import { AuthProvider, useAuth } from "../auth/AuthContext";
import type { AuthMeResponse } from "../types/auth";

function makeSession(token: string): Session {
  return {
    access_token: token,
    refresh_token: "r",
    expires_in: 3600,
    token_type: "bearer",
    user: { id: "11111111-1111-4111-8111-111111111111" },
  } as unknown as Session;
}

const ME: AuthMeResponse = {
  user_id: "11111111-1111-4111-8111-111111111111",
  full_name: "Admin",
  email: "admin@sabziwala.pk",
  contact_phone: null,
  preferred_language: "en",
  roles: ["operational_admin"],
  seller_status: "none",
  seller_id: null,
  is_restricted: false,
  restriction_until: null,
  is_banned: false,
};

type AuthCb = (event: string, session: Session | null) => void;

function setup(signInSession: Session, fetchMe = vi.fn().mockResolvedValue(ME)) {
  let authCb: AuthCb | null = null;
  const client = {
    auth: {
      getSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
      onAuthStateChange: vi.fn().mockImplementation((cb: AuthCb) => {
        authCb = cb;
        return { data: { subscription: { unsubscribe: vi.fn() } } };
      }),
      signInWithPassword: vi.fn().mockResolvedValue({ data: { session: signInSession }, error: null }),
      signOut: vi.fn().mockResolvedValue({ error: null }),
    },
  } as unknown as SupabaseClient;

  function Probe() {
    const { signIn, signOut, loading } = useAuth();
    return (
      <div>
        <span data-testid="loading">{String(loading)}</span>
        <button onClick={() => void signIn("a@b.c", "pw")}>do-signin</button>
        <button onClick={() => void signOut()}>do-signout</button>
      </div>
    );
  }

  render(
    <AuthProvider supabaseClient={client} fetchMeImpl={fetchMe}>
      <Probe />
    </AuthProvider>,
  );

  return {
    fetchMe,
    emit: (event: string, session: Session | null) => {
      act(() => authCb?.(event, session));
    },
    settled: () => waitFor(() => expect(screen.getByTestId("loading")).toHaveTextContent("false")),
  };
}

describe("AuthProvider session_login de-duplication", () => {
  it("SIGNED_IN event then signIn() with the same token sends session_login=true once", async () => {
    const session = makeSession("tok-A");
    const t = setup(session);
    await t.settled();

    t.emit("SIGNED_IN", session);
    await userEvent.click(screen.getByText("do-signin"));
    await t.settled();

    expect(t.fetchMe).toHaveBeenCalledTimes(1);
    expect(t.fetchMe).toHaveBeenCalledWith("tok-A", true);
  });

  it("signIn() then SIGNED_IN event with the same token sends session_login=true once", async () => {
    const session = makeSession("tok-B");
    const t = setup(session);
    await t.settled();

    await userEvent.click(screen.getByText("do-signin"));
    t.emit("SIGNED_IN", session);
    await t.settled();

    expect(t.fetchMe).toHaveBeenCalledTimes(1);
    expect(t.fetchMe).toHaveBeenCalledWith("tok-B", true);
  });

  it("a new sign-in after signOut calls the backend again", async () => {
    const session = makeSession("tok-C");
    const t = setup(session);
    await t.settled();

    t.emit("SIGNED_IN", session);
    await t.settled();
    expect(t.fetchMe).toHaveBeenCalledTimes(1);

    await userEvent.click(screen.getByText("do-signout"));
    await t.settled();

    t.emit("SIGNED_IN", session);
    await t.settled();
    expect(t.fetchMe).toHaveBeenCalledTimes(2);
    expect(t.fetchMe).toHaveBeenLastCalledWith("tok-C", true);
  });

  it("TOKEN_REFRESHED never sends session_login=true", async () => {
    const t = setup(makeSession("tok-D"));
    await t.settled();

    t.emit("SIGNED_IN", makeSession("tok-D"));
    await t.settled();
    t.emit("TOKEN_REFRESHED", makeSession("tok-E"));
    await t.settled();

    expect(t.fetchMe).toHaveBeenCalledTimes(2);
    expect(t.fetchMe).toHaveBeenNthCalledWith(1, "tok-D", true);
    expect(t.fetchMe).toHaveBeenNthCalledWith(2, "tok-E", false);
  });

  it("a failed login fetch clears the guard so the same token can retry", async () => {
    const fetchMe = vi.fn().mockRejectedValueOnce(new Error("boom")).mockResolvedValue(ME);
    const session = makeSession("tok-F");
    const t = setup(session, fetchMe);
    await t.settled();

    t.emit("SIGNED_IN", session);
    await t.settled();
    t.emit("SIGNED_IN", session);
    await t.settled();

    expect(fetchMe).toHaveBeenCalledTimes(2);
  });
});
