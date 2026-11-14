import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { SlotSuggestion, SlotSuggestionsOut } from "@/lib/types";
import { ORG_TZ, requestDetail } from "@/test/fixtures";
import { jsonResponse, membership, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

import { SlotSuggestions } from "./SlotSuggestions";

const dispatcher = membership("DISPATCHER");

function suggestion(extra: Partial<SlotSuggestion>): SlotSuggestion {
  return {
    technician_id: "t-1",
    technician_name: "Azamat Technician",
    start_at: "2026-11-17T08:00:00Z", // 14:00 in Bishkek
    end_at: "2026-11-17T09:00:00Z",
    in_preferred_window: true,
    sla_margin_minutes: 150,
    load_minutes_day: 0,
    available_minutes_day: 540,
    reasons: ["IN_PREFERRED_WINDOW", "BEFORE_SLA_DUE", "LEAST_LOADED", "EARLIEST"],
    ...extra,
  };
}

function out(items: SlotSuggestion[]): SlotSuggestionsOut {
  return {
    items,
    duration_minutes: 60,
    timezone: ORG_TZ,
    searched_from: "2026-11-16T03:10:00Z",
    searched_to: "2026-11-22T18:00:00Z",
    ranking: ["whole visit inside the customer's preferred window", "ends before the SLA deadline", "less loaded technician that day", "earlier start"],
  };
}

const FIRST = [
  suggestion({}),
  suggestion({
    technician_id: "t-2",
    technician_name: "Bakyt Technician",
    start_at: "2026-11-17T09:00:00Z",
    end_at: "2026-11-17T10:00:00Z",
    sla_margin_minutes: 90,
    load_minutes_day: 120,
    reasons: ["IN_PREFERRED_WINDOW", "BEFORE_SLA_DUE"],
  }),
  suggestion({
    technician_id: "t-3",
    technician_name: "Chyngyz Technician",
    start_at: "2026-11-18T03:00:00Z",
    end_at: "2026-11-18T04:00:00Z",
    in_preferred_window: false,
    sla_margin_minutes: -60,
    load_minutes_day: 60,
    reasons: ["OUTSIDE_PREFERRED_WINDOW", "AFTER_SLA_DUE"],
  }),
];

const conflict = {
  error: {
    code: "ASSIGNMENT_CONFLICT",
    message: "The technician already has a visit at this time",
    details: { rejections: [{ code: "OVERLAPS_ASSIGNMENT", message: "Already has a visit 14:00–15:00", details: {} }] },
    request_id: "req-1",
  },
};

function renderSuggestions(routes: Parameters<typeof routeFetch>[0]) {
  const fetchMock = vi.fn(routeFetch(routes));
  vi.stubGlobal("fetch", fetchMock);
  const onChanged = vi.fn();
  const req = requestDetail();
  renderWithSession(<SlotSuggestions orgId={ORG_A} request={req} timeZone={ORG_TZ} onChanged={onChanged} />, {
    membership: dispatcher,
    orgId: ORG_A,
  });
  return { fetchMock, onChanged, req };
}

const suggestionCalls = (fetchMock: ReturnType<typeof vi.fn>) =>
  fetchMock.mock.calls.filter(([u]) => new URL(String(u)).pathname.endsWith("/slot-suggestions"));

describe("SlotSuggestions", () => {
  it("loads only on request and shows three cards with the explanation", async () => {
    const { fetchMock } = renderSuggestions({
      "GET /requests/r-1111111-aaaa/slot-suggestions": () => jsonResponse(200, out(FIRST)),
    });
    expect(suggestionCalls(fetchMock)).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Suggest the best time" }));

    const list = await screen.findByRole("list", { name: "Suggested times" });
    const cards = within(list).getAllByRole("listitem").filter((li) => li.parentElement === list);
    expect(cards).toHaveLength(3);

    const first = within(cards[0]);
    expect(first.getByText("Azamat Technician")).toBeInTheDocument();
    expect(first.getByText(/17 Nov 2026, 14:00 – 15:00/)).toBeInTheDocument();
    expect(first.getByText("Inside the customer's preferred time")).toBeInTheDocument();
    expect(first.getByText("Ends 2 h 30 min before the SLA deadline")).toBeInTheDocument();
    expect(first.getByText("No visits that day (9 h available)")).toBeInTheDocument();
    expect(first.getByText("Earliest")).toBeInTheDocument();
    expect(first.getByText("Least loaded")).toBeInTheDocument();

    expect(within(cards[1]).getByText("2 h of visits that day (9 h available)")).toBeInTheDocument();
    const third = within(cards[2]);
    expect(third.getByText("Outside the customer's preferred time")).toBeInTheDocument();
    expect(third.getByText("Ends 1 h after the SLA deadline")).toBeInTheDocument();
    expect(screen.getByText(/Ranked by: whole visit inside/)).toBeInTheDocument();
  });

  it("assigns through the normal assignment endpoint", async () => {
    const fresh = requestDetail({ status: "SCHEDULED" });
    let body: unknown = null;
    let key: string | null = null;
    const { onChanged } = renderSuggestions({
      "GET /requests/r-1111111-aaaa/slot-suggestions": () => jsonResponse(200, out(FIRST)),
      "POST /requests/r-1111111-aaaa/assignment": (init) => {
        body = JSON.parse(String(init.body));
        key = new Headers(init.headers).get("Idempotency-Key");
        return jsonResponse(201, fresh);
      },
    });
    await userEvent.click(screen.getByRole("button", { name: "Suggest the best time" }));
    await userEvent.click(await screen.findByRole("button", { name: /Assign Bakyt Technician/ }));

    await waitFor(() => expect(onChanged).toHaveBeenCalledWith(fresh));
    expect(body).toEqual({ technician_id: "t-2", start_at: "2026-11-17T09:00:00Z", end_at: "2026-11-17T10:00:00Z" });
    expect(key).toBeTruthy();
  });

  it("on 409 explains it and computes the suggestions again", async () => {
    let calls = 0;
    const second = [suggestion({ technician_id: "t-2", technician_name: "Bakyt Technician" })];
    const { fetchMock, onChanged } = renderSuggestions({
      "GET /requests/r-1111111-aaaa/slot-suggestions": () => {
        calls += 1;
        return jsonResponse(200, out(calls === 1 ? FIRST : second));
      },
      "POST /requests/r-1111111-aaaa/assignment": () => jsonResponse(409, conflict),
    });
    await userEvent.click(screen.getByRole("button", { name: "Suggest the best time" }));
    await userEvent.click(await screen.findByRole("button", { name: /Assign Azamat Technician/ }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("This time is no longer free");
    expect(alert).toHaveTextContent("Already has a visit 14:00–15:00");
    await waitFor(() => expect(suggestionCalls(fetchMock)).toHaveLength(2));
    // The fresh list replaced the old one.
    await waitFor(() => expect(screen.queryByText("Azamat Technician")).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: /Assign Bakyt Technician/ })).toBeInTheDocument();
    expect(onChanged).not.toHaveBeenCalled();
  });

  it("says so when nothing fits", async () => {
    renderSuggestions({ "GET /requests/r-1111111-aaaa/slot-suggestions": () => jsonResponse(200, out([])) });
    await userEvent.click(screen.getByRole("button", { name: "Suggest the best time" }));
    expect(await screen.findByText(/No free time in the next 7 days/)).toBeInTheDocument();
  });
});
