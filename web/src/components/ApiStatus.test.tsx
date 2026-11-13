import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ApiStatus } from "./ApiStatus";

function renderWithClient() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ApiStatus />
    </QueryClientProvider>,
  );
}

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("ApiStatus", () => {
  it("shows 'API ready' when /health/ready returns 200", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, { status: "ok" }));
    vi.stubGlobal("fetch", fetchMock);

    renderWithClient();

    expect(await screen.findByText("API ready")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringMatching(/\/api\/v1\/health\/ready$/),
      expect.anything(),
    );
  });

  it("shows 'API not ready' with the HTTP status and error code on 503", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(503, { error: { code: "DB_UNAVAILABLE", message: "down" } }),
      ),
    );

    renderWithClient();

    expect(await screen.findByText("API not ready")).toBeInTheDocument();
    expect(screen.getByText("HTTP 503 · DB_UNAVAILABLE")).toBeInTheDocument();
    expect(screen.queryByText("API ready")).not.toBeInTheDocument();
  });

  it("shows 'API not ready' when the API is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

    renderWithClient();

    expect(await screen.findByText("API not ready")).toBeInTheDocument();
    expect(screen.getByText("NETWORK_ERROR")).toBeInTheDocument();
  });
});
