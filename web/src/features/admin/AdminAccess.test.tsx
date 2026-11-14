import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { navFor } from "@/components/AppHeader";
import type { Role } from "@/lib/types";
import { page } from "@/test/fixtures";
import { jsonResponse, membership, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

import { AdminOnly } from "./common";
import { StaffPage } from "./StaffPage";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/admin/staff",
  useSearchParams: () => new URLSearchParams(),
}));

describe("WEB-04: only admins see the admin section", () => {
  it("puts “Admin” into the navigation of admins only", () => {
    expect(navFor("ADMIN").map((i) => i.href)).toContain("/admin");
    for (const role of ["DISPATCHER", "TECHNICIAN", "CUSTOMER"] as Role[]) {
      expect(navFor(role).map((i) => i.href)).not.toContain("/admin");
    }
  });

  it.each(["DISPATCHER", "TECHNICIAN", "CUSTOMER"] as Role[])("%s opening an admin page sees “No access” and nothing is loaded", (role) => {
    const fetchMock = vi.fn(routeFetch({}));
    vi.stubGlobal("fetch", fetchMock);
    renderWithSession(
      <AdminOnly>
        <StaffPage />
      </AdminOnly>,
      { membership: membership(role), orgId: ORG_A },
    );

    expect(screen.getByRole("alert")).toHaveTextContent("No access");
    expect(screen.queryByRole("navigation", { name: "Administration" })).not.toBeInTheDocument();
    expect(screen.queryByText("Staff and members")).not.toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("an admin gets the section navigation and the page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        routeFetch({
          "GET /admin/members": () => jsonResponse(200, page([])),
          "GET /admin/technicians": () => jsonResponse(200, page([])),
          "GET /admin/skills": () => jsonResponse(200, page([])),
        }),
      ),
    );
    renderWithSession(
      <AdminOnly>
        <StaffPage />
      </AdminOnly>,
      { membership: membership("ADMIN"), orgId: ORG_A },
    );

    const nav = screen.getByRole("navigation", { name: "Administration" });
    expect(nav).toHaveTextContent("Inventory");
    expect(screen.getByRole("link", { name: "Staff" })).toHaveAttribute("aria-current", "page");
    expect(await screen.findByText("No members found.")).toBeInTheDocument();
  });
});
