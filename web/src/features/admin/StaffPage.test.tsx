import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { Member } from "@/lib/types";
import { page } from "@/test/fixtures";
import { jsonResponse, membership, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

import { StaffPage } from "./StaffPage";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/admin/staff",
  useSearchParams: () => new URLSearchParams(),
}));

const admin = membership("ADMIN");

function member(extra: Partial<Member>): Member {
  return {
    membership_id: "m-x",
    user_id: "u-x",
    email: "x@demo.fixflow.local",
    full_name: "X",
    role: "DISPATCHER",
    is_active: true,
    technician_profile_id: null,
    ...extra,
  };
}

const empty = () => jsonResponse(200, page([]));

describe("StaffPage (ORG-01/04, ROLE-05)", () => {
  it("disabling asks first; after confirming the list shows the member as disabled", async () => {
    const user = userEvent.setup();
    const aida = member({ membership_id: "m-d", user_id: "u-d", full_name: "Aida Dispatcher", email: "aida@demo.fixflow.local" });
    const patched = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn(
        routeFetch({
          "GET /admin/members": () => jsonResponse(200, page([{ ...aida }])),
          "GET /admin/technicians": empty,
          "GET /admin/skills": empty,
          "PATCH /admin/members/m-d": (init) => {
            const body = JSON.parse(String(init.body));
            patched(body);
            Object.assign(aida, body);
            return jsonResponse(200, aida);
          },
        }),
      ),
    );
    renderWithSession(<StaffPage />, { membership: admin, orgId: ORG_A });

    const list = await screen.findByRole("list", { name: "Members" });
    expect(within(list).getByText("Active")).toBeInTheDocument();

    await user.click(within(list).getByRole("button", { name: "Disable" }));
    let dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("Disable Aida Dispatcher?");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    expect(patched).not.toHaveBeenCalled();

    await user.click(within(list).getByRole("button", { name: "Disable" }));
    dialog = await screen.findByRole("alertdialog");
    await user.click(within(dialog).getByRole("button", { name: "Disable" }));

    await waitFor(() => expect(patched).toHaveBeenCalledWith({ is_active: false }));
    expect(await within(list).findByText("Disabled")).toBeInTheDocument();
    expect(within(list).getByRole("button", { name: "Enable" })).toBeInTheDocument();
  });

  it("shows “last admin” (409) next to the role control", async () => {
    const user = userEvent.setup();
    const asel = member({ membership_id: "m-a", user_id: "u-a", full_name: "Asel Admin", role: "ADMIN" });
    vi.stubGlobal(
      "fetch",
      vi.fn(
        routeFetch({
          "GET /admin/members": () => jsonResponse(200, page([asel])),
          "GET /admin/technicians": empty,
          "GET /admin/skills": empty,
          "PATCH /admin/members/m-a": () =>
            jsonResponse(409, { error: { code: "LAST_ADMIN", message: "The organization must keep at least one active admin" } }),
        }),
      ),
    );
    renderWithSession(<StaffPage />, { membership: admin, orgId: ORG_A });

    const select = await screen.findByLabelText("Role", { selector: "#member-role-m-a" });
    await user.selectOptions(select, "DISPATCHER");

    const message = await screen.findByText("The organization must keep at least one active admin.");
    expect(message).toHaveAttribute("id", "member-role-m-a-error");
    expect(select).toHaveAttribute("aria-describedby", "member-role-m-a-error");
    // The control still shows the server's state.
    expect(select).toHaveValue("ADMIN");
  });

  it("shows an existing membership (409) under the email field when adding", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn(
        routeFetch({
          "GET /admin/members": empty,
          "GET /admin/technicians": empty,
          "GET /admin/skills": empty,
          "POST /admin/members": () => jsonResponse(409, { error: { code: "MEMBERSHIP_EXISTS", message: "x" } }),
        }),
      ),
    );
    renderWithSession(<StaffPage />, { membership: admin, orgId: ORG_A });

    await user.click(await screen.findByRole("button", { name: "Add member" }));
    await user.type(screen.getByLabelText(/^Email/), "aida@demo.fixflow.local");
    await user.type(screen.getByLabelText(/^Full name/), "Aida Dispatcher");
    const buttons = screen.getAllByRole("button", { name: "Add member" });
    await user.click(buttons[buttons.length - 1]);

    const message = await screen.findByText("This person is already a member of this organization.");
    expect(message).toHaveAttribute("id", "new-member-email-error");
  });
});
