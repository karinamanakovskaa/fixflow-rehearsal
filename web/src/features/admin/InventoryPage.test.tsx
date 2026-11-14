import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { InventoryItem, Restock } from "@/lib/types";
import { page } from "@/test/fixtures";
import { jsonResponse, membership, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

import { InventoryPage } from "./InventoryPage";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/admin/inventory",
  useSearchParams: () => new URLSearchParams(),
}));

const admin = membership("ADMIN");

function item(extra: Partial<InventoryItem> = {}): InventoryItem {
  return {
    id: "i-1",
    code: "TAP-01",
    name: "Tap cartridge",
    unit: "pcs",
    on_hand: 2,
    reorder_threshold: 3,
    is_low_stock: true,
    unit_price_tyiyn: 45000,
    unit_price_display: "450.00 KGS",
    is_active: true,
    updated_at: "2026-11-10T04:00:00Z",
    ...extra,
  };
}

function restock(extra: Partial<Restock> = {}): Restock {
  return {
    id: "rs-1",
    item_id: "i-1",
    quantity: 2,
    reason: "Initial stock",
    created_by_user_id: "u-a",
    created_by_name: "Asel Admin",
    created_at: "2026-11-01T04:00:00Z",
    on_hand_after: 2,
    ...extra,
  };
}

describe("InventoryPage (INV-01/02/06)", () => {
  it("after a restock the list and the history refresh without a reload", async () => {
    const user = userEvent.setup();
    let onHand = 2;
    const history: Restock[] = [restock()];
    const posted = vi.fn();
    const fetchMock = vi.fn(
      routeFetch({
        "GET /inventory/items": () => jsonResponse(200, page([item({ on_hand: onHand, is_low_stock: onHand <= 3 })])),
        "GET /inventory/items/i-1/restocks": () => jsonResponse(200, page([...history])),
        "POST /inventory/items/i-1/restocks": (init) => {
          const body = JSON.parse(String(init.body));
          posted(body);
          onHand += body.quantity;
          const row = restock({ id: "rs-2", quantity: body.quantity, reason: body.reason, on_hand_after: onHand });
          history.unshift(row);
          return jsonResponse(201, row);
        },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    renderWithSession(<InventoryPage />, { membership: admin, orgId: ORG_A });

    const list = await screen.findByRole("list", { name: "Stock items" });
    expect(within(list).getByText("Low stock")).toBeInTheDocument();
    expect(list).toHaveTextContent("On hand: 2 pcs");
    await user.click(within(list).getByRole("button", { name: "Restock history" }));
    expect(await screen.findByText(/Initial stock/)).toBeInTheDocument();

    await user.click(within(list).getByRole("button", { name: "Restock" }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Add stock" }));
    expect(await within(dialog).findByText("Give a reason (at least 3 characters).")).toBeInTheDocument();
    expect(posted).not.toHaveBeenCalled();

    await user.type(within(dialog).getByLabelText(/Quantity to add/), "5");
    await user.type(within(dialog).getByLabelText(/Reason/), "Delivery from supplier");
    await user.click(within(dialog).getByRole("button", { name: "Add stock" }));

    await waitFor(() => expect(posted).toHaveBeenCalledWith({ quantity: 5, reason: "Delivery from supplier" }));
    await waitFor(() => expect(list).toHaveTextContent("On hand: 7 pcs"));
    expect(within(list).queryByText("Low stock")).not.toBeInTheDocument();
    const historyList = await screen.findByRole("list", { name: "Restock history of TAP-01" });
    await waitFor(() => expect(historyList).toHaveTextContent("+5 pcs · Delivery from supplier"));
  });

  it("shows a 422 from the server under the quantity field", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn(
        routeFetch({
          "GET /inventory/items": () => jsonResponse(200, page([item()])),
          "POST /inventory/items/i-1/restocks": () =>
            jsonResponse(422, {
              error: {
                code: "VALIDATION_ERROR",
                message: "Invalid input",
                details: { errors: [{ loc: ["body", "quantity"], msg: "Input should be less than or equal to 1000000" }] },
              },
            }),
        }),
      ),
    );
    renderWithSession(<InventoryPage />, { membership: admin, orgId: ORG_A });

    await user.click(await screen.findByRole("button", { name: "Restock" }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText(/Quantity to add/), "5");
    await user.type(within(dialog).getByLabelText(/Reason/), "Delivery");
    await user.click(within(dialog).getByRole("button", { name: "Add stock" }));

    const message = await within(dialog).findByText("Input should be less than or equal to 1000000");
    expect(message).toHaveAttribute("id", "restock-quantity-error");
    expect(within(dialog).getByLabelText(/Quantity to add/)).toHaveAttribute("aria-invalid", "true");
  });

  it("shows a taken code (409) under the code field of a new item", async () => {
    const user = userEvent.setup();
    const created = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn(
        routeFetch({
          "GET /inventory/items": () => jsonResponse(200, page([item()])),
          "POST /inventory/items": (init) => {
            created(JSON.parse(String(init.body)));
            return jsonResponse(409, { error: { code: "ITEM_CODE_TAKEN", message: "Code taken" } });
          },
        }),
      ),
    );
    renderWithSession(<InventoryPage />, { membership: admin, orgId: ORG_A });

    await user.click(await screen.findByRole("button", { name: "New item" }));
    await user.type(screen.getByLabelText(/^Code/), "TAP-01");
    await user.type(screen.getByLabelText(/^Name/), "Another tap");
    await user.type(screen.getByLabelText(/Price per unit/), "1 250,50");
    await user.click(screen.getByRole("button", { name: "Create item" }));

    await waitFor(() =>
      expect(created).toHaveBeenCalledWith({
        code: "TAP-01",
        name: "Another tap",
        unit: "pcs",
        reorder_threshold: 0,
        unit_price_tyiyn: 125050,
        initial_quantity: 0,
      }),
    );
    const message = await screen.findByText("Another stock item already has this code.");
    expect(message).toHaveAttribute("id", "item-code-error");
  });
});
