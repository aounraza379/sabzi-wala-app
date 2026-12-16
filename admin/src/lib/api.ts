import type { ApiErrorEnvelope, AuthMeResponse } from "../types/auth";

export const DEFAULT_API_BASE_URL = "http://localhost:8000";

export function getApiBaseUrl(override?: string): string {
  const raw = override ?? (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? DEFAULT_API_BASE_URL;
  const trimmed = raw.trim();
  const resolved = trimmed.length > 0 ? trimmed : DEFAULT_API_BASE_URL;
  return resolved.replace(/\/+$/, "");
}

export class ApiRequestError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;
  readonly requestId: string | null;

  constructor(params: {
    status: number;
    code: string;
    message: string;
    details?: unknown;
    requestId?: string | null;
  }) {
    super(params.message);
    this.name = "ApiRequestError";
    this.status = params.status;
    this.code = params.code;
    this.details = params.details ?? null;
    this.requestId = params.requestId ?? null;
  }
}

export interface ApiFetchOptions extends RequestInit {
  token?: string | null;
  baseUrl?: string;
  fetchImpl?: typeof fetch;
}

function isApiErrorEnvelope(payload: unknown): payload is ApiErrorEnvelope {
  if (!payload || typeof payload !== "object") return false;
  const maybeError = (payload as Record<string, unknown>).error;
  if (!maybeError || typeof maybeError !== "object") return false;
  const errObj = maybeError as Record<string, unknown>;
  return typeof errObj.code === "string" && typeof errObj.message === "string";
}

export async function apiFetch<T>(path: string, options: ApiFetchOptions = {}): Promise<T> {
  const { token, baseUrl, fetchImpl = fetch, headers: rawHeaders, ...rest } = options;
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const url = `${getApiBaseUrl(baseUrl)}${normalizedPath}`;

  const headers = new Headers(rawHeaders);
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }
  if (rest.body && !(rest.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetchImpl(url, {
    ...rest,
    headers,
  });

  if (!response.ok) {
    let parsed: unknown = null;
    try {
      parsed = await response.json();
    } catch {
      parsed = null;
    }

    if (isApiErrorEnvelope(parsed)) {
      throw new ApiRequestError({
        status: response.status,
        code: parsed.error.code,
        message: parsed.error.message,
        details: parsed.error.details ?? null,
        requestId: parsed.error.request_id ?? null,
      });
    }

    throw new ApiRequestError({
      status: response.status,
      code: "HTTP_ERROR",
      message: response.statusText || `Request failed with status ${response.status}`,
      details: parsed,
      requestId: null,
    });
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export async function getAuthMe(
  token: string,
  sessionLogin = false,
  options: { baseUrl?: string; fetchImpl?: typeof fetch } = {},
): Promise<AuthMeResponse> {
  const query = sessionLogin ? "?session_login=true" : "";
  return apiFetch<AuthMeResponse>(`/api/v1/auth/me${query}`, {
    method: "GET",
    token,
    baseUrl: options.baseUrl,
    fetchImpl: options.fetchImpl,
  });
}
