import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { jsonResponse, makeMe, membership, ORG_A, ORG_B, testQueryClient } from "@/test/utils";

import { ORG_STORAGE_KEY, SessionProvider, useSession } from "./session";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: vi.fn() }),
  usePathname: () => "/",
}));

function Probe() {
  const { orgId, switchOrg, status } = useSession();
  return (
    <div>
      <p>status: {status}</p>
      <p>org: {orgId}</p>
      <button onClick={() => switchOrg(ORG_B)}>switch</button>
    </div>
  );
}

describe("organization switch (WEB-07)", () => {
  it("drops every cached query of the previous org and keeps the user", async () => {
    const me = makeMe([membership("DISPATCHER", ORG_A, "Org A"), membership("CUSTOMER", ORG_B, "Org B")]);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(200, me)));
    window.localStorage.removeItem(ORG_STORAGE_KEY);
    const client = testQueryClient();
    client.setQueryData(["org", ORG_A, "requests", "list", {}], { items: [{ id: "secret" }] });
    client.setQueryData(["org", ORG_A, "notifications"], { items: [], unread_count: 3 });
    const user = userEvent.setup();

    render(
      <QueryClientProvider client={client}>
        <SessionProvider>
          <Probe />
        </SessionProvider>
      </QueryClientProvider>,
    );
    expect(await screen.findByText(`org: ${ORG_A}`)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "switch" }));

    expect(screen.getByText(`org: ${ORG_B}`)).toBeInTheDocument();
    expect(client.getQueryCache().findAll({ queryKey: ["org"] })).toHaveLength(0);
    expect(client.getQueryData(["me"])).toEqual(me);
    expect(window.localStorage.getItem(ORG_STORAGE_KEY)).toBe(ORG_B);
    expect(push).toHaveBeenCalledWith("/");
  });

  it("ignores a stored org the user is not a member of", async () => {
    window.localStorage.setItem(ORG_STORAGE_KEY, "33333333-3333-4333-8333-333333333333");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse(200, makeMe([membership("CUSTOMER", ORG_A)]))),
    );
    render(
      <QueryClientProvider client={testQueryClient()}>
        <SessionProvider>
          <Probe />
        </SessionProvider>
      </QueryClientProvider>,
    );
    expect(await screen.findByText(`org: ${ORG_A}`)).toBeInTheDocument();
  });
});
