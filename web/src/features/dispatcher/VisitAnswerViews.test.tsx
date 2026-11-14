import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ScheduleOut, SlotSuggestion, SlotSuggestionsOut, VisitAnswer } from "@/lib/types";
import { listItem, ORG_TZ, page, requestDetail } from "@/test/fixtures";
import { jsonResponse, membership, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

import { ScheduleView } from "./ScheduleView";
import { SlotSuggestions } from "./SlotSuggestions";
import { StaffRequestList } from "./StaffRequestList";

// Phase 14: what dispatchers see of the customer's answer to a planned visit.

const nav = vi.hoisted(() => ({ search: "", replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: nav.replace }),
  usePathname: () => "/requests",
  useSearchParams: () => new URLSearchParams(nav.search),
}));

const dispatcher = membership("DISPATCHER");

// Tuesday 17.11.26, 14:00-17:00 in Bishkek (UTC+6).
const ASKS: VisitAnswer = {
  response: "CANNOT_ATTEND",
  responded_at: "2026-11-14T10:00:00Z",
  window_start_at: "2026-11-17T08:00:00Z",
  window_end_at: "2026-11-17T11:00:00Z",
  comment: "Nobody has the key in the morning",
};
const CONFIRMED: VisitAnswer = {
  response: "CONFIRMED",
  responded_at: "2026-11-14T10:00:00Z",
  window_start_at: null,
  window_end_at: null,
  comment: null,
};

describe("request list: customer answer badge and filter", () => {
  beforeEach(() => nav.replace.mockClear());

  function renderList(search: string) {
    nav.search = search;
    const fetchMock = vi.fn(
      routeFetch({
        "GET /requests": () =>
          jsonResponse(
            200,
            page([
              listItem({ id: "r-asks-0001", title: "Cafe sink drains slowly", status: "SCHEDULED", visit_response: ASKS }),
              listItem({ id: "r-conf-0002", title: "Entrance door", status: "SCHEDULED", visit_response: CONFIRMED }),
            ]),
          ),
        "GET /categories": () => jsonResponse(200, page([])),
        "GET /properties": () => jsonResponse(200, page([])),
        "GET /schedule": () =>
          jsonResponse(200, { view: "week", timezone: ORG_TZ, days: [], start_at: "2026-11-15T18:00:00Z", end_at: "2026-11-22T18:00:00Z", technicians: [] }),
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    renderWithSession(<StaffRequestList />, { membership: dispatcher, orgId: ORG_A });
    return fetchMock;
  }

  it("shows who asks to reschedule and who confirmed", async () => {
    renderList("");
    const list = await screen.findByRole("list", { name: "Request list" });
    expect(within(list).getByText("Asks to reschedule: Tue 17.11.26, 14:00–17:00")).toBeInTheDocument();
    expect(within(list).getByText("Customer confirmed")).toBeInTheDocument();
  });

  it("the “Customer answer” filter goes to the URL and to the server", async () => {
    const user = userEvent.setup();
    renderList("");
    await screen.findByText("Cafe sink drains slowly");
    await user.selectOptions(screen.getByLabelText("Customer answer"), "CANNOT_ATTEND");
    const arg = String(nav.replace.mock.calls.at(-1)?.[0] ?? "");
    expect(new URLSearchParams(arg.split("?")[1]).get("visit_response")).toBe("CANNOT_ATTEND");

    const fetchMock = renderList("visit_response=CANNOT_ATTEND");
    await screen.findAllByText("Cafe sink drains slowly");
    const urls = fetchMock.mock.calls.map(([u]) => new URL(String(u))).filter((u) => u.pathname === "/api/v1/requests");
    expect(urls[0].searchParams.get("visit_response")).toBe("CANNOT_ATTEND");
  });
});

describe("calendar: the answer is on the visit", () => {
  it("names the wished window on the visit card", async () => {
    nav.search = "date=2026-11-16&view=week";
    const week: ScheduleOut = {
      view: "week",
      timezone: ORG_TZ,
      days: ["2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20", "2026-11-21", "2026-11-22"],
      start_at: "2026-11-15T18:00:00Z",
      end_at: "2026-11-22T18:00:00Z",
      technicians: [
        {
          technician_id: "t-1",
          full_name: "Azamat Technician",
          is_active: true,
          availability: [],
          time_off: [],
          has_conflicts: false,
          assignments: [
            {
              id: "as-1",
              request_id: "r-1",
              request_title: "Cafe sink drains slowly",
              request_status: "SCHEDULED",
              status: "SCHEDULED",
              is_active: true,
              start_at: "2026-11-16T03:00:00Z",
              end_at: "2026-11-16T04:00:00Z",
              timezone: ORG_TZ,
              conflicts: [],
              customer_response: ASKS,
            },
          ],
        },
      ],
    };
    vi.stubGlobal("fetch", vi.fn(routeFetch({ "GET /schedule": () => jsonResponse(200, week) })));
    renderWithSession(<ScheduleView />, { membership: dispatcher, orgId: ORG_A });
    const link = await screen.findByRole("link", { name: /Cafe sink drains slowly/ });
    expect(within(link).getByText("Asks to reschedule: Tue 17.11.26, 14:00–17:00")).toBeInTheDocument();
  });
});

describe("Smart Slot Finder in the reschedule form", () => {
  it("asks for reschedule suggestions and hands the chosen one over instead of booking", async () => {
    const user = userEvent.setup();
    const suggestion: SlotSuggestion = {
      technician_id: "t-1",
      technician_name: "Azamat Technician",
      start_at: "2026-11-17T08:00:00Z",
      end_at: "2026-11-17T09:00:00Z",
      in_preferred_window: true,
      sla_margin_minutes: null,
      load_minutes_day: 0,
      available_minutes_day: 540,
      reasons: ["IN_PREFERRED_WINDOW", "NO_SLA_DUE"],
    };
    const out: SlotSuggestionsOut = {
      items: [suggestion],
      duration_minutes: 60,
      timezone: ORG_TZ,
      searched_from: "2026-11-14T10:00:00Z",
      searched_to: "2026-11-21T18:00:00Z",
      ranking: ["whole visit inside the customer's preferred window"],
    };
    const fetchMock = vi.fn(routeFetch({ "GET /requests/r-1111111-aaaa/slot-suggestions": () => jsonResponse(200, out) }));
    vi.stubGlobal("fetch", fetchMock);
    const onPick = vi.fn();
    const onChanged = vi.fn();
    renderWithSession(
      <SlotSuggestions orgId={ORG_A} request={requestDetail({ status: "SCHEDULED" })} timeZone={ORG_TZ} onChanged={onChanged} onPick={onPick} />,
      { membership: dispatcher, orgId: ORG_A },
    );

    await user.click(screen.getByRole("button", { name: "Suggest the best time" }));
    await user.click(await screen.findByRole("button", { name: /Use for the new time: Azamat Technician/ }));

    expect(onPick).toHaveBeenCalledWith(suggestion);
    expect(onChanged).not.toHaveBeenCalled();
    const calls = fetchMock.mock.calls.map(([u, init]) => ({ url: new URL(String(u)), method: (init as RequestInit)?.method ?? "GET" }));
    expect(calls.every((c) => c.method === "GET")).toBe(true);
    expect(calls[0].url.searchParams.get("reschedule")).toBe("true");
  });
});
