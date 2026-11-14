import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { AssetDetail } from "@/lib/types";
import { page } from "@/test/fixtures";
import { jsonResponse, membership, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

import { AssetPage } from "./AssetPage";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/assets/a-1",
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({ id: "a-1" }),
}));

const ASSET: AssetDetail = {
  id: "a-1",
  property_id: "p-1",
  code: "BOILER-01",
  name: "Gas boiler",
  asset_type: "Boiler",
  status: "ACTIVE",
  serial_number: "SN-77",
  installed_on: "2024-03-01",
  notes: "",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  property: {
    id: "p-1",
    name: "Tunduk Business Center",
    address: "1 Chui Ave",
    access_instructions: "",
    is_active: true,
    customer_membership_id: null,
    created_at: "2026-01-01T00:00:00Z",
  },
  open_requests: [
    { id: "r-open", title: "Boiler makes noise", status: "SCHEDULED", priority: "HIGH", created_at: "2026-11-10T04:00:00Z", completed_at: null },
  ],
  last_completed: {
    id: "r-done",
    title: "Annual boiler service",
    status: "CLOSED",
    priority: "NORMAL",
    created_at: "2026-10-01T04:00:00Z",
    completed_at: "2026-10-02T08:00:00Z",
  },
  next_planned: { plan_id: "pm-1", title: "Monthly boiler check", date: "2026-12-01" },
};

describe("AssetPage (ASSET-04/05)", () => {
  it("shows open work, the last completed and the next planned service, and history", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        routeFetch({
          "GET /assets/a-1": () => jsonResponse(200, ASSET),
          "GET /assets/a-1/history": () =>
            jsonResponse(
              200,
              page([
                {
                  id: "h-1",
                  occurred_at: "2026-10-02T08:00:00Z",
                  event_type: "REQUEST_COMPLETED",
                  summary: "Work completed",
                  request_id: "r-done",
                  request_title: "Annual boiler service",
                  actor_user_id: "u-t",
                  actor_name: "Azamat Technician",
                },
              ]),
            ),
        }),
      ),
    );
    const m = membership("DISPATCHER");
    renderWithSession(<AssetPage />, { membership: m, orgId: ORG_A });

    expect(await screen.findByRole("heading", { name: /Gas boiler \(BOILER-01\)/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Boiler makes noise/ })).toHaveAttribute("href", "/requests/r-open");
    expect(screen.getAllByRole("link", { name: /Annual boiler service/ })[0]).toHaveAttribute("href", "/requests/r-done");
    expect(screen.getByText("01 Dec 2026: Monthly boiler check")).toBeInTheDocument();
    expect(await screen.findByText("Work completed")).toBeInTheDocument();
    expect(screen.getByText(/Azamat Technician · request completed/)).toBeInTheDocument();
  });
});
