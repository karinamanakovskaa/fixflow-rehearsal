import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { page } from "@/test/fixtures";
import { jsonResponse, membership, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

import { SettingsPage } from "./SettingsPage";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/admin",
  useSearchParams: () => new URLSearchParams(),
}));

const admin = membership("ADMIN");
const settings = { id: ORG_A, name: "Org A", slug: "org-a", timezone: "Asia/Bishkek", currency: "KGS" };
const hours = { intervals: [{ weekday: 0, start_time: "09:00:00", end_time: "18:00:00" }] };

describe("SettingsPage (ORG-01/02)", () => {
  it("warns about SLA recalculation before adding a holiday and shows a duplicate date under the field", async () => {
    const user = userEvent.setup();
    const posted = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn(
        routeFetch({
          "GET /admin/settings": () => jsonResponse(200, settings),
          "GET /admin/working-hours": () => jsonResponse(200, hours),
          "GET /admin/holidays": () => jsonResponse(200, page([{ id: "h-1", day: "2026-11-20", name: "Demo holiday" }])),
          "POST /admin/holidays": (init) => {
            posted(JSON.parse(String(init.body)));
            return jsonResponse(409, { error: { code: "HOLIDAY_EXISTS", message: "exists" } });
          },
        }),
      ),
    );
    renderWithSession(<SettingsPage />, { membership: admin, orgId: ORG_A });

    expect(await screen.findByText(/Demo holiday/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/^Date/), { target: { value: "2026-11-20" } });
    await user.type(screen.getByLabelText(/^Name/, { selector: "#holiday-name" }), "Same day again");
    await user.click(screen.getByRole("button", { name: "Add holiday" }));

    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("SLA deadlines of all open requests will be recalculated");
    expect(posted).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole("button", { name: "Add holiday" }));

    await waitFor(() => expect(posted).toHaveBeenCalledWith({ day: "2026-11-20", name: "Same day again" }));
    const message = await screen.findByText("This day is already a holiday.");
    expect(message).toHaveAttribute("id", "holiday-day-error");
    expect(screen.getByLabelText(/^Date/)).toHaveAttribute("aria-invalid", "true");
  });

  it("saving working hours asks first, then sends the weekly intervals", async () => {
    const user = userEvent.setup();
    const put = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn(
        routeFetch({
          "GET /admin/settings": () => jsonResponse(200, settings),
          "GET /admin/working-hours": () => jsonResponse(200, hours),
          "GET /admin/holidays": () => jsonResponse(200, page([])),
          "PUT /admin/working-hours": (init) => {
            const body = JSON.parse(String(init.body));
            put(body);
            return jsonResponse(200, body);
          },
        }),
      ),
    );
    renderWithSession(<SettingsPage />, { membership: admin, orgId: ORG_A });

    await user.click(await screen.findByRole("button", { name: "Add interval on Saturday" }));
    await user.click(screen.getByRole("button", { name: "Save working hours" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("SLA deadlines of all open requests will be recalculated");
    await user.click(within(dialog).getByRole("button", { name: "Save working hours" }));

    await waitFor(() =>
      expect(put).toHaveBeenCalledWith({
        intervals: [
          { weekday: 0, start_time: "09:00:00", end_time: "18:00:00" },
          { weekday: 5, start_time: "09:00:00", end_time: "18:00:00" },
        ],
      }),
    );
  });
});
