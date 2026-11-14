import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { CostsReport, DailyReport, DashboardReport, ReportPeriod, UtilizationReport } from "@/lib/types";
import { page } from "@/test/fixtures";
import { jsonResponse, membership, renderWithSession, routeFetch } from "@/test/utils";

import { ReportsPage } from "./ReportsPage";

const nav = vi.hoisted(() => ({ search: "", replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: nav.replace }),
  usePathname: () => "/reports",
  useSearchParams: () => new URLSearchParams(nav.search),
}));

const dispatcher = membership("DISPATCHER");

const period: ReportPeriod = {
  date_from: "2026-11-01",
  date_to: "2026-11-14",
  days: 14,
  timezone: "Asia/Bishkek",
  start_at: "2026-10-31T18:00:00Z",
  end_at: "2026-11-14T18:00:00Z",
};

const dashboard: DashboardReport = {
  period,
  by_status: [
    { status: "SUBMITTED", count: 4 },
    { status: "TRIAGED", count: 3 },
    { status: "CANCELED", count: 0 },
  ],
  open_count: 7,
  overdue_count: 5,
  completed_in_period: 11,
  upcoming_visits: [
    {
      assignment_id: "a-1",
      request_id: "r-1",
      request_title: "Kitchen tap is leaking",
      technician_id: "t-1",
      technician_name: "Azamat Technician",
      start_at: "2026-11-16T04:00:00Z",
      end_at: "2026-11-16T05:00:00Z",
      status: "SCHEDULED",
    },
  ],
  utilization: { technicians: 3, scheduled_minutes: 600, available_minutes: 2400, utilization_pct: 25, overloaded: false },
};

const daily: DailyReport = {
  period,
  unit: "requests",
  days: [
    { date: "2026-11-13", created: 2, completed: 1 },
    { date: "2026-11-14", created: 3, completed: 0 },
  ],
  by_priority: [
    { priority: "LOW", count: 1 },
    { priority: "NORMAL", count: 3 },
    { priority: "HIGH", count: 1 },
  ],
  by_category: [{ category_id: "c-1", category_name: "Plumbing repair", count: 5 }],
};

function utilization(offset = 0): UtilizationReport {
  return {
    period,
    methodology: "Scheduled minutes of active visits divided by available minutes.",
    totals: { technicians: 21, scheduled_minutes: 1200, available_minutes: 1000, utilization_pct: 120, overloaded: true },
    items: [
      { technician_id: "t-1", name: "Azamat Technician", scheduled_minutes: 600, available_minutes: 480, utilization_pct: 125, overloaded: true },
    ],
    total: 21,
    limit: 20,
    offset,
  };
}

const costs: CostsReport = {
  period,
  currency: "KGS",
  approved_estimates_count: 2,
  approved_estimates_total_tyiyn: 12345678,
  approved_estimates_total_display: "123 456,78 KGS",
  materials_used_count: 3,
  materials_used_total_tyiyn: 150050,
  materials_used_total_display: "1 500,50 KGS",
};

function render(search = "", overrides: Record<string, () => Response> = {}) {
  nav.search = search;
  const fetchMock = vi.fn(
    routeFetch({
      "GET /reports/dashboard": () => jsonResponse(200, dashboard),
      "GET /reports/daily": () => jsonResponse(200, daily),
      "GET /reports/utilization": () => jsonResponse(200, utilization()),
      "GET /reports/costs": () => jsonResponse(200, costs),
      "GET /categories": () => jsonResponse(200, page([{ id: "c-1", name: "Plumbing repair", description: "", default_duration_minutes: 60 }])),
      "GET /properties": () => jsonResponse(200, page([])),
      "GET /schedule": () =>
        jsonResponse(200, {
          view: "week",
          timezone: "Asia/Bishkek",
          days: [],
          start_at: period.start_at,
          end_at: period.end_at,
          technicians: [],
        }),
      ...overrides,
    }),
  );
  vi.stubGlobal("fetch", fetchMock);
  renderWithSession(<ReportsPage />, { membership: dispatcher, orgId: dispatcher.organization_id });
  return fetchMock;
}

const reportUrls = (fetchMock: ReturnType<typeof vi.fn>) =>
  fetchMock.mock.calls.map(([u]) => new URL(String(u))).filter((u) => u.pathname.startsWith("/api/v1/reports/"));

describe("ReportsPage (REPORT-01..06)", () => {
  beforeEach(() => nav.replace.mockClear());

  it("shows the dashboard numbers, both charts with units and the amounts", async () => {
    render();
    const tiles = await screen.findByRole("list", { name: "Key numbers" });
    expect(within(tiles).getByText("Open requests").closest("li")).toHaveTextContent("7");
    expect(within(tiles).getByText("SLA overdue").closest("li")).toHaveTextContent("5");
    expect(within(tiles).getByText("Completed").closest("li")).toHaveTextContent("11");
    expect(within(tiles).getByText("Technician load").closest("li")).toHaveTextContent("25.0 %");
    // Zero statuses are left out; every count links to the list.
    expect(screen.getByRole("link", { name: "Submitted" })).toHaveAttribute("href", "/requests?status=SUBMITTED");
    expect(screen.queryByRole("link", { name: "Canceled" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Kitchen tap is leaking" })).toHaveAttribute("href", "/requests/r-1");

    expect(await screen.findByText("New and completed requests per day")).toBeInTheDocument();
    expect(screen.getByText(/Unit: requests per local day \(Asia\/Bishkek\)\. Total: 5 new, 1 completed\./)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Line chart: 5 new and 1 completed requests over 2 days/ })).toBeInTheDocument();
    expect(screen.getByText("New requests by priority")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Bar chart: Low 1, Normal 3, High 1 requests" })).toBeInTheDocument();
    expect(within(screen.getByRole("table", { name: "New requests by category" })).getByText("5 requests")).toBeInTheDocument();

    // Money comes formatted by the server, never computed in the browser.
    expect(await screen.findByText("123 456,78 KGS")).toBeInTheDocument();
    expect(screen.getByText("1 500,50 KGS")).toBeInTheDocument();
    expect(screen.getByText(/not money received/)).toBeInTheDocument();

    // Utilization is not capped at 100 % and says so.
    expect(await screen.findByText("125.0 %")).toBeInTheDocument();
    expect(screen.getAllByText("overloaded")).toHaveLength(1);
    expect(screen.getByText("All 21 technician(s)")).toBeInTheDocument();
  });

  it("sends the URL filters to every report and pages utilization on the server", async () => {
    const fetchMock = render("date_from=2026-11-01&date_to=2026-11-07&category_id=c-1&offset=20", {
      "GET /reports/utilization": () => jsonResponse(200, utilization(20)),
    });
    await screen.findByText("All 21 technician(s)");
    const urls = reportUrls(fetchMock);
    expect(new Set(urls.map((u) => u.pathname))).toEqual(
      new Set(["/api/v1/reports/dashboard", "/api/v1/reports/daily", "/api/v1/reports/utilization", "/api/v1/reports/costs"]),
    );
    for (const u of urls) {
      expect(u.searchParams.get("date_from")).toBe("2026-11-01");
      expect(u.searchParams.get("date_to")).toBe("2026-11-07");
      expect(u.searchParams.get("category_id")).toBe("c-1");
    }
    const util = urls.find((u) => u.pathname.endsWith("/utilization"));
    expect(util?.searchParams.get("limit")).toBe("20");
    expect(util?.searchParams.get("offset")).toBe("20");

    await userEvent.selectOptions(screen.getByLabelText("Category"), "");
    const arg = String(nav.replace.mock.calls.at(-1)?.[0] ?? "");
    const params = new URLSearchParams(arg.split("?")[1] ?? "");
    expect(params.get("category_id")).toBeNull();
    expect(params.get("offset")).toBeNull(); // a filter change goes back to the first page
    expect(params.get("date_from")).toBe("2026-11-01");

    await userEvent.click(screen.getByRole("button", { name: "Previous" }));
    const back = new URLSearchParams(String(nav.replace.mock.calls.at(-1)?.[0] ?? "").split("?")[1] ?? "");
    expect(back.get("offset")).toBeNull();
  });

  it("shows empty states for an empty period", async () => {
    render("", {
      "GET /reports/daily": () =>
        jsonResponse(200, {
          ...daily,
          days: daily.days.map((d) => ({ ...d, created: 0, completed: 0 })),
          by_priority: daily.by_priority.map((p) => ({ ...p, count: 0 })),
          by_category: [],
        }),
      "GET /reports/dashboard": () => jsonResponse(200, { ...dashboard, by_status: [], upcoming_visits: [] }),
    });
    expect(await screen.findByText("No requests were created in this period.")).toBeInTheDocument();
    expect(screen.getByText("No requests match the filters.")).toBeInTheDocument();
    expect(screen.getByText("No visits planned.")).toBeInTheDocument();
  });

  it("explains a failed report instead of showing zeros", async () => {
    render("", {
      "GET /reports/costs": () =>
        jsonResponse(500, { error: { code: "INTERNAL", message: "boom", details: {}, request_id: "rid-1" } }),
    });
    await waitFor(() => expect(screen.getByText(/Server error.*rid-1/)).toBeInTheDocument());
    expect(screen.queryByText("1 500,50 KGS")).not.toBeInTheDocument();
  });
});
