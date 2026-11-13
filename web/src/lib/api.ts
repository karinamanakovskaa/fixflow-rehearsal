/** Base URL of the FixFlow API as seen from the browser (baked in at build time). */
export const API_BASE_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(
  /\/+$/,
  "",
);

export type ReadinessResult =
  | { ready: true }
  | { ready: false; status: number | null; code: string | null };

/**
 * Calls GET /api/v1/health/ready. Never throws: a network error or a non-2xx
 * response is reported as `ready: false` so the UI can show it honestly.
 */
export async function fetchReadiness(signal?: AbortSignal): Promise<ReadinessResult> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/v1/health/ready`, {
      cache: "no-store",
      signal,
    });
  } catch {
    return { ready: false, status: null, code: "NETWORK_ERROR" };
  }
  if (response.ok) {
    return { ready: true };
  }
  let code: string | null = null;
  try {
    const body: unknown = await response.json();
    code = extractErrorCode(body);
  } catch {
    code = null;
  }
  return { ready: false, status: response.status, code };
}

function extractErrorCode(body: unknown): string | null {
  if (typeof body !== "object" || body === null || !("error" in body)) return null;
  const error = (body as { error: unknown }).error;
  if (typeof error !== "object" || error === null || !("code" in error)) return null;
  const code = (error as { code: unknown }).code;
  return typeof code === "string" ? code : null;
}
