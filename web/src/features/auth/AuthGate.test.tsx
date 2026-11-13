import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { SessionProvider } from "@/providers/session";
import { jsonResponse, makeMe, membership, testQueryClient } from "@/test/utils";

import { AuthGate } from "./AuthGate";

const replace = vi.fn();
const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace, push }),
  usePathname: () => "/requests/new",
}));

function renderGate(roles?: ("CUSTOMER" | "DISPATCHER")[]) {
  const client = testQueryClient();
  return render(
    <QueryClientProvider client={client}>
      <SessionProvider>
        <AuthGate roles={roles}>
          <p>Secret page</p>
        </AuthGate>
      </SessionProvider>
    </QueryClientProvider>,
  );
}

describe("AuthGate (protected routes)", () => {
  it("sends an anonymous visitor to the sign-in page and back afterwards", async () => {
    replace.mockClear();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse(401, { error: { code: "UNAUTHENTICATED", message: "x" } })),
    );
    renderGate();

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login?next=%2Frequests%2Fnew"));
    expect(screen.queryByText("Secret page")).not.toBeInTheDocument();
  });

  it("shows the page to a signed-in member", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(200, makeMe([membership("CUSTOMER")]))));
    renderGate(["CUSTOMER"]);

    expect(await screen.findByText("Secret page")).toBeInTheDocument();
  });

  it("does not show a page of another role", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(200, makeMe([membership("DISPATCHER")]))));
    renderGate(["CUSTOMER"]);

    expect(await screen.findByText("No access")).toBeInTheDocument();
    expect(screen.queryByText("Secret page")).not.toBeInTheDocument();
  });

  it("never shows the page while the session is being checked", () => {
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(() => {})));
    renderGate();

    expect(screen.getByLabelText("Loading")).toBeInTheDocument();
    expect(screen.queryByText("Secret page")).not.toBeInTheDocument();
  });
});
