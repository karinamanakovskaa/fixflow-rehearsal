import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { listItem, page } from "@/test/fixtures";
import { jsonResponse, membership, renderWithSession, routeFetch } from "@/test/utils";

import { StaffRequestList } from "./StaffRequestList";

// The URL is the state: the test controls what the router "has" and records replace().
const nav = vi.hoisted(() => ({ search: "", replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: nav.replace }),
  usePathname: () => "/requests",
  useSearchParams: () => new URLSearchParams(nav.search),
}));

const dispatcher = membership("DISPATCHER");

function routes() {
  return {
    "GET /requests": () => jsonResponse(200, page([listItem({ status: "SUBMITTED", sla_status: "OVERDUE" })], 41)),
    "GET /categories": () =>
      jsonResponse(200, page([{ id: "c-1", name: "Plumbing repair", description: "", default_duration_minutes: 60 }])),
    "GET /properties": () => jsonResponse(200, page([])),
    "GET /schedule": () =>
      jsonResponse(200, {
        view: "week",
        timezone: "Asia/Bishkek",
        days: [],
        start_at: "2026-11-15T18:00:00Z",
        end_at: "2026-11-22T18:00:00Z",
        technicians: [
          { technician_id: "t-1", full_name: "Azamat Technician", is_active: true, availability: [], time_off: [], assignments: [], has_conflicts: false },
        ],
      }),
  };
}

function render(search: string) {
  nav.search = search;
  const fetchMock = vi.fn(routeFetch(routes()));
  vi.stubGlobal("fetch", fetchMock);
  renderWithSession(<StaffRequestList />, { membership: dispatcher, orgId: dispatcher.organization_id });
  return fetchMock;
}

function listUrls(fetchMock: ReturnType<typeof vi.fn>): URL[] {
  return fetchMock.mock.calls.map(([u]) => new URL(String(u))).filter((u) => u.pathname === "/api/v1/requests");
}

function lastReplace(): URLSearchParams {
  const arg = String(nav.replace.mock.calls.at(-1)?.[0] ?? "");
  expect(arg.startsWith("/requests")).toBe(true);
  return new URLSearchParams(arg.split("?")[1] ?? "");
}

describe("StaffRequestList: search, filters and sorting live in the URL (REQ-04)", () => {
  beforeEach(() => nav.replace.mockClear());

  it("sends the filters from the URL to the server", async () => {
    const fetchMock = render("q=leak&status=SUBMITTED&status=TRIAGED&sla_status=OVERDUE&priority=HIGH&sort=-priority&offset=20");

    await screen.findByText("Kitchen tap is leaking");
    const url = listUrls(fetchMock)[0];
    expect(url.searchParams.get("q")).toBe("leak");
    expect(url.searchParams.getAll("status")).toEqual(["SUBMITTED", "TRIAGED"]);
    expect(url.searchParams.getAll("sla_status")).toEqual(["OVERDUE"]);
    expect(url.searchParams.get("priority")).toBe("HIGH");
    expect(url.searchParams.get("sort")).toBe("-priority");
    expect(url.searchParams.get("offset")).toBe("20");
    expect(url.searchParams.get("limit")).toBe("20");
    // The form shows the same state after a reload.
    expect(screen.getByLabelText(/Search by number/)).toHaveValue("leak");
    expect(screen.getByLabelText("Priority")).toHaveValue("HIGH");
    expect(screen.getByLabelText("Sort")).toHaveValue("-priority");
    expect(screen.getByText("41 requests match the filters")).toBeInTheDocument();
  });

  it("sorts by the nearest SLA deadline by default", async () => {
    const fetchMock = render("");
    await screen.findByText("Kitchen tap is leaking");
    expect(listUrls(fetchMock)[0].searchParams.get("sort")).toBe("sla_due_at");
  });

  it("a changed filter is written to the URL and goes back to the first page", async () => {
    const user = userEvent.setup();
    render("q=leak&offset=20");
    await screen.findByText("Kitchen tap is leaking");

    await user.selectOptions(screen.getByLabelText("SLA"), "attention");
    let params = lastReplace();
    expect(params.getAll("sla_status")).toEqual(["AT_RISK", "OVERDUE"]);
    expect(params.get("q")).toBe("leak");
    expect(params.has("offset")).toBe(false);

    await user.selectOptions(screen.getByLabelText("Status"), "open");
    params = lastReplace();
    expect(params.getAll("status")).toEqual(["SUBMITTED", "TRIAGED", "SCHEDULED", "ACCEPTED", "IN_PROGRESS", "BLOCKED", "REOPENED"]);

    await screen.findByRole("option", { name: "Azamat Technician" });
    await user.selectOptions(screen.getByLabelText("Technician"), "t-1");
    expect(lastReplace().get("technician_id")).toBe("t-1");
  });

  it("search is submitted to the URL; reset clears everything", async () => {
    const user = userEvent.setup();
    render("priority=LOW&offset=40");
    await screen.findByText("Kitchen tap is leaking");

    const input = screen.getByLabelText(/Search by number/);
    await user.clear(input);
    await user.type(input, "  Chui  ");
    await user.click(screen.getByRole("button", { name: "Search" }));
    const params = lastReplace();
    expect(params.get("q")).toBe("Chui");
    expect(params.get("priority")).toBe("LOW");
    expect(params.has("offset")).toBe(false);

    await user.click(screen.getByRole("button", { name: /Reset filters/ }));
    expect(nav.replace).toHaveBeenLastCalledWith("/requests", { scroll: false });
  });

  it("the pager writes the offset to the URL", async () => {
    const user = userEvent.setup();
    render("");
    await screen.findByText("Kitchen tap is leaking");
    await user.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(lastReplace().get("offset")).toBe("20"));
  });
});
