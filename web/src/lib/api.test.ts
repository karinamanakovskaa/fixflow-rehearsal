import { describe, expect, it, vi } from "vitest";

import { jsonResponse } from "@/test/utils";

import { ApiError, apiFetch, SESSION_EXPIRED_EVENT } from "./api";

describe("apiFetch", () => {
  it("sends the session cookie, X-Org-Id and the idempotency key", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, { ok: true }));
    vi.stubGlobal("fetch", fetchMock);

    await apiFetch("/requests", { method: "POST", orgId: "org-1", idempotencyKey: "key-12345", body: { a: 1 } });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toMatch(/\/api\/v1\/requests$/);
    expect(init.credentials).toBe("include");
    expect(init.headers["X-Org-Id"]).toBe("org-1");
    expect(init.headers["Idempotency-Key"]).toBe("key-12345");
    expect(init.body).toBe(JSON.stringify({ a: 1 }));
  });

  it("turns an error body into ApiError with field errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(422, {
          error: {
            code: "VALIDATION_ERROR",
            message: "Request validation failed",
            details: { errors: [{ loc: ["body", "title"], msg: "String should have at least 5 characters" }] },
            request_id: "rid-1",
          },
        }),
      ),
    );

    const error = await apiFetch("/requests").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    const apiError = error as ApiError;
    expect([apiError.status, apiError.code, apiError.requestId]).toEqual([422, "VALIDATION_ERROR", "rid-1"]);
    expect(apiError.fieldErrors).toEqual({ title: "String should have at least 5 characters" });
  });

  it("announces an expired session on 401, but not for a quiet call", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async () => jsonResponse(401, { error: { code: "SESSION_EXPIRED", message: "x" } })),
    );
    const listener = vi.fn();
    window.addEventListener(SESSION_EXPIRED_EVENT, listener);

    await expect(apiFetch("/requests")).rejects.toMatchObject({ status: 401, code: "SESSION_EXPIRED" });
    expect(listener).toHaveBeenCalledTimes(1);
    await expect(apiFetch("/auth/login", { quiet401: true })).rejects.toMatchObject({ status: 401 });
    expect(listener).toHaveBeenCalledTimes(1);

    window.removeEventListener(SESSION_EXPIRED_EVENT, listener);
  });

  it("reports a network failure as status 0", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(apiFetch("/me")).rejects.toMatchObject({ status: 0, code: "NETWORK_ERROR" });
  });
});
