import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import type { Session } from "@supabase/supabase-js";
import { vi } from "vitest";
import { AuthProvider, type AuthContextValue } from "../auth/AuthContext";

export function makeAuthValue(overrides: Partial<AuthContextValue> = {}): AuthContextValue {
  return {
    session: { access_token: "test-token" } as Session,
    me: null,
    loading: false,
    isOperationalAdmin: true,
    isSuperAdmin: false,
    isAdmin: true,
    denialReason: null,
    signIn: vi.fn(),
    signOut: vi.fn(),
    refreshMe: vi.fn(),
    ...overrides,
  };
}

export function renderWithAuth(
  ui: ReactElement,
  overrides: Partial<AuthContextValue> = {},
) {
  return render(<AuthProvider value={makeAuthValue(overrides)}>{ui}</AuthProvider>);
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

export interface RecordedCall {
  url: string;
  method: string;
  body: unknown;
}

/** Installs a global fetch stub that routes through `handler` and records every call. */
export function stubFetch(
  handler: (call: RecordedCall) => Response | Promise<Response> | undefined,
): RecordedCall[] {
  const calls: RecordedCall[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const call: RecordedCall = {
        url: String(url),
        method: init?.method ?? "GET",
        body: init?.body ? JSON.parse(init.body as string) : null,
      };
      calls.push(call);
      const res = await handler(call);
      return res ?? jsonResponse({ error: { code: "NOT_FOUND", message: "unmocked" } }, 404);
    }),
  );
  return calls;
}
