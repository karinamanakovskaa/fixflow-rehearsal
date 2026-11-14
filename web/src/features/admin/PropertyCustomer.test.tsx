import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { PropertyPage } from "@/features/dispatcher/Properties";
import type { PropertyOut } from "@/lib/types";
import { page } from "@/test/fixtures";
import { jsonResponse, membership, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/properties/p-1",
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({ id: "p-1" }),
}));

const property: PropertyOut = {
  id: "p-1",
  name: "Tunduk Business Center",
  address: "1 Chui Ave",
  access_instructions: "",
  customer_membership_id: null,
  is_active: true,
  created_at: "2026-11-01T04:00:00Z",
};

describe("Property customer link (ASSET-01, phase 9 gap)", () => {
  it("an admin links the property to an active customer", async () => {
    const user = userEvent.setup();
    const patched = vi.fn();
    let current = { ...property };
    const fetchMock = vi.fn(
      routeFetch({
        // The page reads the property again after saving: answer like the server would.
        "GET /properties/p-1": () => jsonResponse(200, current),
        "GET /assets": () => jsonResponse(200, page([])),
        "GET /admin/members": () =>
          jsonResponse(
            200,
            page([
              {
                membership_id: "m-c",
                user_id: "u-c",
                email: "customer.a@demo.fixflow.local",
                full_name: "Kanykei Customer",
                role: "CUSTOMER",
                is_active: true,
                technician_profile_id: null,
              },
            ]),
          ),
        "PATCH /properties/p-1": (init) => {
          const body = JSON.parse(String(init.body));
          patched(body);
          current = { ...current, ...body };
          return jsonResponse(200, current);
        },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    renderWithSession(<PropertyPage />, { membership: membership("ADMIN"), orgId: ORG_A });

    const select = await screen.findByLabelText("Customer");
    await waitFor(() => expect(screen.getByRole("option", { name: /Kanykei Customer/ })).toBeInTheDocument());
    const membersUrl = fetchMock.mock.calls.map(([u]) => new URL(String(u))).find((u) => u.pathname === "/api/v1/admin/members");
    expect(membersUrl?.searchParams.get("role")).toBe("CUSTOMER");
    expect(membersUrl?.searchParams.get("is_active")).toBe("true");

    await user.selectOptions(select, "m-c");
    await waitFor(() => expect(patched).toHaveBeenCalledWith({ customer_membership_id: "m-c" }));
    await waitFor(() => expect(select).toHaveValue("m-c"));
  });

  it("a dispatcher only sees whether a customer is linked and never asks for the member list", async () => {
    const fetchMock = vi.fn(
      routeFetch({
        "GET /properties/p-1": () => jsonResponse(200, property),
        "GET /assets": () => jsonResponse(200, page([])),
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    renderWithSession(<PropertyPage />, { membership: membership("DISPATCHER"), orgId: ORG_A });

    expect(await screen.findByText("No customer linked (set by an admin)")).toBeInTheDocument();
    expect(screen.queryByLabelText("Customer")).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([u]) => new URL(String(u)).pathname === "/api/v1/admin/members")).toBe(false);
  });
});
