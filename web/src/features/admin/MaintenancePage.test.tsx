import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { MaintenancePlan } from "@/lib/types";
import { page } from "@/test/fixtures";
import { jsonResponse, membership, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

import { MaintenancePage } from "./MaintenancePage";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/admin/maintenance",
  useSearchParams: () => new URLSearchParams(),
}));

const admin = membership("ADMIN");

function plan(extra: Partial<MaintenancePlan> = {}): MaintenancePlan {
  return {
    id: "pl-1",
    asset_id: "a-1",
    asset_code: "HVAC-01",
    asset_name: "Roof air conditioner",
    asset_status: "ACTIVE",
    category_id: "c-1",
    category_name: "HVAC service",
    title: "Monthly filter change",
    description: "Replace the filters and check the drain.",
    priority: "NORMAL",
    first_date: "2026-11-01",
    frequency: "MONTHLY",
    is_active: true,
    next_occurrence: "2026-12-01",
    generated_count: 1,
    last_occurrence_date: "2026-11-01",
    created_at: "2026-10-01T04:00:00Z",
    updated_at: "2026-10-01T04:00:00Z",
    ...extra,
  };
}

describe("MaintenancePage (PM-01..05)", () => {
  it("disabling a plan asks first and refreshes the list", async () => {
    const user = userEvent.setup();
    let active = true;
    const patched = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn(
        routeFetch({
          // The page lists active plans only by default.
          "GET /maintenance-plans": () => jsonResponse(200, page(active ? [plan()] : [])),
          "PATCH /maintenance-plans/pl-1": (init) => {
            patched(JSON.parse(String(init.body)));
            active = false;
            return jsonResponse(200, plan({ is_active: false, next_occurrence: null }));
          },
        }),
      ),
    );
    renderWithSession(<MaintenancePage />, { membership: admin, orgId: ORG_A });

    const list = await screen.findByRole("list", { name: "Maintenance plans" });
    expect(list).toHaveTextContent("Monthly filter change");
    expect(list).toHaveTextContent("Generated: 1");
    await user.click(within(list).getByRole("button", { name: "Disable" }));
    const dialog = await screen.findByRole("alertdialog");
    await user.click(within(dialog).getByRole("button", { name: "Disable plan" }));

    await waitFor(() => expect(patched).toHaveBeenCalledWith({ is_active: false }));
    expect(await screen.findByText("No maintenance plans yet.")).toBeInTheDocument();
  });

  it("“Generate now” sends a retry-safe command and shows what was created", async () => {
    const user = userEvent.setup();
    const generate = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn(
        routeFetch({
          "GET /maintenance-plans": () => jsonResponse(200, page([plan()])),
          "POST /maintenance-plans/generate": (init) => {
            generate(new Headers(init.headers).get("Idempotency-Key"));
            return jsonResponse(200, {
              as_of: null,
              organizations: 1,
              plans_checked: 1,
              created: 2,
              already_existing: 1,
              skipped: [],
              created_request_ids: ["r-1", "r-2"],
            });
          },
        }),
      ),
    );
    renderWithSession(<MaintenancePage />, { membership: admin, orgId: ORG_A });

    await user.click(await screen.findByRole("button", { name: "Generate now" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("running it twice creates nothing new");
    await user.click(within(dialog).getByRole("button", { name: "Generate" }));

    await waitFor(() => expect(generate).toHaveBeenCalledTimes(1));
    expect(generate.mock.calls[0][0]).toMatch(/^[0-9a-f-]{36}$/);
    const result = await screen.findByRole("status", { name: "Generation result" });
    expect(result).toHaveTextContent("2 new requests, 1 already existed (never duplicated), 0 plans skipped.");
  });
});
