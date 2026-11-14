import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { RequestDetailView } from "@/features/requests/RequestDetailView";
import type { Priority } from "@/lib/types";
import { action, listItem, page, requestDetail } from "@/test/fixtures";
import { jsonResponse, membership, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

import { StaffRequestList } from "./StaffRequestList";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/requests/r-1111111-aaaa",
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({ id: "r-1111111-aaaa" }),
}));

const dispatcher = membership("DISPATCHER");

describe("WEB-08: a successful dispatcher command refreshes the lists without a reload", () => {
  it("after triage the request list fetches again and shows the new priority", async () => {
    const user = userEvent.setup();
    let priority: Priority = "NORMAL";
    const triage = vi.fn();
    const fetchMock = vi.fn(
      routeFetch({
        "GET /requests": () => jsonResponse(200, page([listItem({ priority })])),
        "GET /requests/r-1111111-aaaa": () =>
          jsonResponse(200, requestDetail({ priority, allowed_actions: [action("triage", { reason_required: true })] })),
        "GET /requests/r-1111111-aaaa/estimates": () => jsonResponse(200, page([])),
        "GET /requests/r-1111111-aaaa/notes": () => jsonResponse(200, page([])),
        "GET /categories": () =>
          jsonResponse(200, page([{ id: "c-1", name: "Plumbing repair", description: "", default_duration_minutes: 60 }])),
        "GET /properties": () => jsonResponse(200, page([])),
        "GET /schedule": () =>
          jsonResponse(200, { view: "week", timezone: "Asia/Bishkek", days: [], start_at: "", end_at: "", technicians: [] }),
        "PATCH /requests/r-1111111-aaaa/triage": (init) => {
          triage(JSON.parse(String(init.body)));
          priority = "HIGH";
          return jsonResponse(200, requestDetail({ priority, allowed_actions: [action("triage", { reason_required: true })] }));
        },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    renderWithSession(
      <>
        <RequestDetailView />
        <StaffRequestList />
      </>,
      { membership: dispatcher, orgId: ORG_A },
    );

    const list = await screen.findByRole("list", { name: "Request list" });
    expect(within(list).getByText("Priority: Normal")).toBeInTheDocument();
    const listCalls = () => fetchMock.mock.calls.filter(([u]) => new URL(String(u)).pathname === "/api/v1/requests").length;
    const before = listCalls();

    await user.selectOptions(await screen.findByLabelText("Priority", { selector: "#triage-priority" }), "HIGH");
    await user.type(screen.getByLabelText(/Reason for the change/), "Water reaches the electrics");
    await user.click(screen.getByRole("button", { name: "Save category and priority" }));

    await waitFor(() => expect(triage).toHaveBeenCalledWith({ priority: "HIGH", reason: "Water reaches the electrics" }));
    await waitFor(() => expect(listCalls()).toBeGreaterThan(before));
    await waitFor(() => expect(within(list).getByText("Priority: High")).toBeInTheDocument());
  });
});
