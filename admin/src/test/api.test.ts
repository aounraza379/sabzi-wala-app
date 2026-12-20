import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiRequestError, apiFetch, getApiBaseUrl, getAuthMe } from "../lib/api";

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("API client", () => {
  it("defaults to http://localhost:8000 and strips trailing slashes", () => {
    vi.stubEnv("VITE_API_BASE_URL", "");
    expect(getApiBaseUrl()).toBe("http://localhost:8000");

    vi.stubEnv("VITE_API_BASE_URL", "https://api.sabziwala.pk///");
    expect(getApiBaseUrl()).toBe("https://api.sabziwala.pk");

    vi.stubEnv("VITE_API_BASE_URL", "/");
    expect(getApiBaseUrl()).toBe("");
  });

  it("attaches Authorization Bearer header and uses VITE_API_BASE_URL", async () => {
    vi.stubEnv("VITE_API_BASE_URL", "https://api.example.test/");

    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const result = await apiFetch<{ ok: boolean }>("/api/v1/health", {
      token: "jwt-token-123",
      fetchImpl: fetchMock,
    });

    expect(result).toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [calledUrl, calledInit] = fetchMock.mock.calls[0];
    expect(calledUrl).toBe("https://api.example.test/api/v1/health");
    const headers = new Headers(calledInit?.headers);
    expect(headers.get("Authorization")).toBe("Bearer jwt-token-123");
    expect(headers.get("Accept")).toBe("application/json");
  });

  it("parses canonical backend error envelope into ApiRequestError", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(
        JSON.stringify({
          error: {
            code: "ACCOUNT_BANNED",
            message: "This account has been permanently banned.",
            details: { reason: "fraud" },
            request_id: "req-abc-123",
          },
        }),
        {
          status: 403,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );

    let caught: unknown;
    try {
      await apiFetch("/api/v1/auth/me", {
        token: "banned-token",
        baseUrl: "http://localhost:8000",
        fetchImpl: fetchMock,
      });
    } catch (err) {
      caught = err;
    }

    expect(caught).toBeInstanceOf(ApiRequestError);
    const apiErr = caught as ApiRequestError;
    expect(apiErr.status).toBe(403);
    expect(apiErr.code).toBe("ACCOUNT_BANNED");
    expect(apiErr.message).toBe("This account has been permanently banned.");
    expect(apiErr.details).toEqual({ reason: "fraud" });
    expect(apiErr.requestId).toBe("req-abc-123");
  });

  it("getAuthMe calls /api/v1/auth/me with optional session_login flag", async () => {
    const mePayload = {
      user_id: "11111111-1111-4111-8111-111111111111",
      full_name: "Ops Admin",
      email: "ops@sabziwala.pk",
      contact_phone: null,
      preferred_language: "en",
      roles: ["operational_admin"],
      seller_status: "none",
      seller_id: null,
      is_restricted: false,
      restriction_until: null,
      is_banned: false,
    };

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () =>
      new Response(JSON.stringify(mePayload), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const me = await getAuthMe("tok-1", false, {
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });
    expect(me.roles).toEqual(["operational_admin"]);
    expect(fetchMock.mock.calls[0][0]).toBe("http://localhost:8000/api/v1/auth/me");

    await getAuthMe("tok-1", true, {
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });
    expect(fetchMock.mock.calls[1][0]).toBe(
      "http://localhost:8000/api/v1/auth/me?session_login=true",
    );
  });
});
