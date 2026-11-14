import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { page } from "@/test/fixtures";
import { jsonResponse, membership, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

import { AuditPage } from "./AuditPage";

const replace = vi.fn();
let search = new URLSearchParams();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace }),
  usePathname: () => "/admin/audit",
  useSearchParams: () => search,
}));

const admin = membership("ADMIN");

describe("AuditPage (ORG-05)", () => {
  it("sends the URL filters to the API, shows entries and a new filter goes back to page one", async () => {
    const user = userEvent.setup();
    replace.mockClear();
    search = new URLSearchParams("action=category.updated&offset=20");
    const fetchMock = vi.fn(
      routeFetch({
        "GET /audit-events": () =>
          jsonResponse(
            200,
            page(
              [
                {
                  id: "e-1",
                  created_at: "2026-11-06T04:00:00Z",
                  actor_user_id: "u-a",
                  actor_name: "Asel Admin",
                  action: "category.updated",
                  object_type: "service_category",
                  object_id: "c1",
                  before: { name: "old" },
                  after: { name: "new" },
                  request_id: "req-1",
                  ip: "203.0.113.7",
                },
              ],
              21,
            ),
          ),
        "GET /audit-events/facets": () =>
          jsonResponse(200, { actions: ["category.created", "category.updated"], object_types: ["service_category"] }),
        "GET /admin/members": () =>
          jsonResponse(
            200,
            page([
              {
                membership_id: "m-a",
                user_id: "u-a",
                email: "a@demo.fixflow.local",
                full_name: "Asel Admin",
                role: "ADMIN",
                is_active: true,
                technician_profile_id: null,
              },
            ]),
          ),
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    renderWithSession(<AuditPage />, { membership: admin, orgId: ORG_A });

    const entries = await screen.findByRole("list", { name: "Audit entries" });
    expect(entries).toHaveTextContent("category.updated");
    expect(entries).toHaveTextContent("By Asel Admin · IP 203.0.113.7");
    const feedUrl = fetchMock.mock.calls.map(([u]) => new URL(String(u))).find((u) => u.pathname === "/api/v1/audit-events");
    expect(feedUrl?.searchParams.get("action")).toBe("category.updated");
    expect(feedUrl?.searchParams.get("offset")).toBe("20");

    await waitFor(() => expect(screen.getByRole("option", { name: "Asel Admin" })).toBeInTheDocument());
    await user.selectOptions(screen.getByLabelText("Who"), "u-a");
    expect(replace).toHaveBeenCalledWith("/admin/audit?action=category.updated&actor=u-a", { scroll: false });
  });

  it("does not ask the server for an impossible period", async () => {
    search = new URLSearchParams("from=2026-11-10&to=2026-11-01");
    const fetchMock = vi.fn(routeFetch({}));
    vi.stubGlobal("fetch", fetchMock);
    renderWithSession(<AuditPage />, { membership: admin, orgId: ORG_A });

    expect(await screen.findByText(/must not be before the “From” date/)).toBeInTheDocument();
    expect(screen.getByLabelText("To")).toHaveAttribute("aria-invalid", "true");
    expect(fetchMock.mock.calls.some(([u]) => new URL(String(u)).pathname === "/api/v1/audit-events")).toBe(false);
  });
});
