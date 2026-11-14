import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { page, requestDetail } from "@/test/fixtures";
import { jsonResponse, membership, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

import { StaffEstimates } from "./StaffEstimates";

describe("StaffEstimates (EST-01/02)", () => {
  it("sends som typed by the dispatcher as integer tyiyn and checks the fields first", async () => {
    const user = userEvent.setup();
    const created = vi.fn();
    const fetchMock = vi.fn(
      routeFetch({
        "GET /requests/r-1111111-aaaa/estimates": () => jsonResponse(200, page([])),
        "POST /requests/r-1111111-aaaa/estimates": (init) => {
          created(JSON.parse(String(init.body)));
          return jsonResponse(201, {});
        },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const m = membership("DISPATCHER");
    renderWithSession(<StaffEstimates orgId={ORG_A} request={requestDetail()} timeZone="Asia/Bishkek" />, {
      membership: m,
      orgId: ORG_A,
    });

    await user.click(await screen.findByRole("button", { name: /Create estimate/ }));
    await user.type(screen.getByLabelText(/Rate, som per hour/), "1500,5");
    await user.click(screen.getByRole("button", { name: /Add line/ }));
    await user.type(screen.getByLabelText("Item"), "Tap cartridge");
    await user.clear(screen.getByLabelText("Quantity"));
    await user.type(screen.getByLabelText("Quantity"), "2");
    await user.type(screen.getByLabelText("Price, som"), "12.345");
    await user.click(screen.getByRole("button", { name: "Create draft" }));
    expect(await screen.findByText(/at most 2 decimals/)).toBeInTheDocument();
    expect(created).not.toHaveBeenCalled();

    await user.clear(screen.getByLabelText("Price, som"));
    await user.type(screen.getByLabelText("Price, som"), "1 250");
    await user.click(screen.getByRole("button", { name: "Create draft" }));
    await waitFor(() =>
      expect(created).toHaveBeenCalledWith({
        labor_minutes: 60,
        labor_rate_tyiyn_per_hour: 150050,
        lines: [{ inventory_item_id: null, description: "Tap cartridge", quantity: 2, unit_price_tyiyn: 125000 }],
      }),
    );
  });
});
