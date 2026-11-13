/** Base URL of the FixFlow API as seen from the browser (baked in at build time). */
export const API_BASE_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(
  /\/+$/,
  "",
);

export const API_PREFIX = "/api/v1";

/** Fired on `window` when an API call answers 401: the session expired or was revoked. */
export const SESSION_EXPIRED_EVENT = "fixflow:session-expired";

/** A structured API error: `{"error": {code, message, details, request_id}}` (or network). */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;
  readonly requestId: string | null;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {},
    requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }

  /**
   * 422 field errors as `{field: message}`. FastAPI reports `loc` like
   * `["body", "title"]`; we keep the last name part (`title`, `rating`, ...).
   */
  get fieldErrors(): Record<string, string> {
    const result: Record<string, string> = {};
    const errors = this.details.errors;
    if (!Array.isArray(errors)) return result;
    for (const item of errors) {
      if (typeof item !== "object" || item === null) continue;
      const loc = (item as { loc?: unknown }).loc;
      const msg = (item as { msg?: unknown }).msg;
      if (!Array.isArray(loc) || typeof msg !== "string") continue;
      const field = [...loc].reverse().find((p) => typeof p === "string" && p !== "body");
      if (typeof field === "string" && !(field in result)) {
        result[field] = msg.replace(/^Value error, /, "");
      }
    }
    return result;
  }
}

export interface ApiOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  /** JSON body, or FormData for uploads. */
  body?: unknown;
  /** Selected organization (X-Org-Id). Every org-scoped call must pass it. */
  orgId?: string | null;
  /** Client command id for retry-safe commands (Idempotency-Key header). */
  idempotencyKey?: string;
  query?: Record<string, string | number | boolean | string[] | null | undefined>;
  signal?: AbortSignal;
  /** Do not announce a 401 as an expired session (e.g. wrong password at login). */
  quiet401?: boolean;
}

export function apiUrl(path: string, query?: ApiOptions["query"]): string {
  const url = new URL(`${API_BASE_URL}${API_PREFIX}${path}`);
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) value.forEach((v) => url.searchParams.append(key, v));
    else url.searchParams.set(key, String(value));
  }
  return url.toString();
}

/** URL of an uploaded image for `<img src>`: the org goes in the query string. */
export function fileUrl(contentUrl: string, orgId: string): string {
  return `${API_BASE_URL}${contentUrl}?org_id=${encodeURIComponent(orgId)}`;
}

async function parseError(response: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  const error =
    typeof body === "object" && body !== null && "error" in body
      ? (body as { error: Record<string, unknown> }).error
      : null;
  const code = typeof error?.code === "string" ? error.code : `HTTP_${response.status}`;
  const message = typeof error?.message === "string" ? error.message : response.statusText;
  const details =
    typeof error?.details === "object" && error.details !== null
      ? (error.details as Record<string, unknown>)
      : {};
  const requestId =
    typeof error?.request_id === "string"
      ? error.request_id
      : response.headers.get("X-Request-ID");
  return new ApiError(response.status, code, message, details, requestId);
}

/**
 * Calls the API with the session cookie. Throws `ApiError` for every non-2xx answer and
 * for network failures (status 0). A 401 also fires `SESSION_EXPIRED_EVENT` so the app
 * can ask the user to sign in again without leaving the page (AUTH-04).
 */
export async function apiFetch<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  let body: BodyInit | undefined;
  if (options.body instanceof FormData) {
    body = options.body;
  } else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }
  if (options.orgId) headers["X-Org-Id"] = options.orgId;
  if (options.idempotencyKey) headers["Idempotency-Key"] = options.idempotencyKey;

  let response: Response;
  try {
    response = await fetch(apiUrl(path, options.query), {
      method: options.method ?? "GET",
      headers,
      body,
      credentials: "include",
      cache: "no-store",
      signal: options.signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(0, "NETWORK_ERROR", "Cannot reach the server. Check your connection.");
  }
  if (!response.ok) {
    const error = await parseError(response);
    if (error.status === 401 && !options.quiet401 && typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT));
    }
    throw error;
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export type ReadinessResult =
  | { ready: true }
  | { ready: false; status: number | null; code: string | null };

/**
 * Calls GET /api/v1/health/ready. Never throws: a network error or a non-2xx
 * response is reported as `ready: false` so the UI can show it honestly.
 */
export async function fetchReadiness(signal?: AbortSignal): Promise<ReadinessResult> {
  try {
    await apiFetch("/health/ready", { signal, quiet401: true });
    return { ready: true };
  } catch (err) {
    if (err instanceof ApiError) {
      return {
        ready: false,
        status: err.status === 0 ? null : err.status,
        code: err.code.startsWith("HTTP_") ? null : err.code,
      };
    }
    return { ready: false, status: null, code: "NETWORK_ERROR" };
  }
}
