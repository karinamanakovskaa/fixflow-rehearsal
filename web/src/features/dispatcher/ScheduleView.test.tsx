import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ScheduleOut } from "@/lib/types";
import { jsonResponse, membership, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

import { ScheduleView } from "./ScheduleView";

const nav = vi.hoisted(() => ({ search: "", replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: nav.replace }),
  usePathname: () => "/schedule",
  useSearchParams: () => new URLSearchParams(nav.search),
}));

const DAYS = ["2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20", "2026-11-21", "2026-11-22"];

const WEEK: ScheduleOut = {
  view: "week",
  timezone: "Asia/Bishkek",
  days: DAYS,
  start_at: "2026-11-15T18:00:00Z",
  end_at: "2026-11-22T18:00:00Z",
  technicians: [
    {
      technician_id: "t-1",
      full_name: "Azamat Technician",
      is_active: true,
      availability: [{ day: "2026-11-16", start_at: "2026-11-16T03:00:00Z", end_at: "2026-11-16T12:00:00Z" }],
      time_off: [{ id: "off-1", technician_id: "t-1", start_at: "2026-11-17T03:00:00Z", end_at: "2026-11-17T12:00:00Z", reason: "Vacation" }],
      assignments: [
        {
          id: "as-1",
          request_id: "r-1",
          request_title: "Boiler check",
          request_status: "SCHEDULED",
          status: "SCHEDULED",
          is_active: true,
          start_at: "2026-11-17T04:00:00Z",
          end_at: "2026-11-17T05:00:00Z",
          timezone: "Asia/Bishkek",
          conflicts: ["TIME_OFF"],
        },
      ],
      has_conflicts: true,
    },
    {
      technician_id: "t-2",
      full_name: "Bakyt Electrician",
      is_active: false,
      availability: [],
      time_off: [],
      assignments: [],
      has_conflicts: false,
    },
  ],
};

function render(search: string) {
  nav.search = search;
  const fetchMock = vi.fn(routeFetch({ "GET /schedule": () => jsonResponse(200, WEEK) }));
  vi.stubGlobal("fetch", fetchMock);
  const m = membership("DISPATCHER");
  renderWithSession(<ScheduleView />, { membership: m, orgId: ORG_A });
  return fetchMock;
}

describe("ScheduleView (SCHED-07)", () => {
  beforeEach(() => nav.replace.mockClear());

  it("asks for the week from the URL and names conflicts and time off in text", async () => {
    const fetchMock = render("date=2026-11-18&view=week");
    expect(await screen.findByText("Boiler check")).toBeInTheDocument();
    const url = new URL(String(fetchMock.mock.calls[0][0]));
    expect(url.searchParams.get("date")).toBe("2026-11-18");
    expect(url.searchParams.get("view")).toBe("week");

    expect(screen.getByText("Conflict: Time off")).toBeInTheDocument();
    expect(screen.getByText(/Time off: Vacation/)).toBeInTheDocument();
    expect(screen.getByText("Disabled")).toBeInTheDocument();
    expect(screen.getByText("Conflicts")).toBeInTheDocument();
    expect(screen.getByText(/1 visit\(s\) with conflicts/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Boiler check/ })).toHaveAttribute("href", "/requests/r-1");
  });

  it("navigation keeps the period in the URL", async () => {
    const user = userEvent.setup();
    render("date=2026-11-18&view=week");
    await screen.findByText("Boiler check");

    const lastUrl = () => {
      const [path, options] = nav.replace.mock.calls.at(-1) ?? [];
      expect(options).toEqual({ scroll: false });
      const [pathname, query] = String(path).split("?");
      expect(pathname).toBe("/schedule");
      return Object.fromEntries(new URLSearchParams(query));
    };

    await user.click(screen.getByRole("button", { name: "Next week" }));
    expect(lastUrl()).toEqual({ date: "2026-11-25", view: "week" });

    await user.click(screen.getByRole("button", { name: "Day" }));
    expect(lastUrl()).toEqual({ date: "2026-11-18" });
  });
});
