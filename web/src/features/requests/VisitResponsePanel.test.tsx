import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { RequestDetail } from "@/lib/types";
import { requestDetail } from "@/test/fixtures";
import { jsonResponse, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

import { VisitResponsePanel } from "./VisitResponsePanel";

// Monday 16 Nov 2026, 09:00-11:00 in Bishkek (UTC+6).
const VISIT = {
  id: "as-1",
  technician_id: "t-1",
  technician_name: "Timur Technician",
  start_at: "2026-11-16T03:00:00Z",
  end_at: "2026-11-16T05:00:00Z",
  status: "SCHEDULED",
  customer_response: null,
};

function scheduled(extra: Partial<RequestDetail> = {}): RequestDetail {
  return requestDetail({ status: "SCHEDULED", current_assignment: VISIT, ...extra });
}

function renderPanel(req: RequestDetail, canRespond = true) {
  const onChanged = vi.fn();
  const bodies: Record<string, unknown>[] = [];
  const fetchMock = vi.fn(
    routeFetch({
      [`POST /requests/${req.id}/visit-response`]: (init) => {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        bodies.push(body);
        return jsonResponse(
          200,
          scheduled({
            current_assignment: {
              ...VISIT,
              customer_response: {
                response: body.response as "CONFIRMED" | "CANNOT_ATTEND",
                responded_at: "2026-11-14T10:00:00Z",
                window_start_at: (body.preferred_start_at as string) ?? null,
                window_end_at: (body.preferred_end_at as string) ?? null,
                comment: (body.comment as string) ?? null,
              },
            },
          }),
        );
      },
    }),
  );
  vi.stubGlobal("fetch", fetchMock);
  renderWithSession(
    <VisitResponsePanel orgId={ORG_A} request={req} canRespond={canRespond} timeZone="Asia/Bishkek" onChanged={onChanged} />,
  );
  return { onChanged, bodies, fetchMock };
}

describe("VisitResponsePanel (phase 14: customer visit confirmation)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows the planned visit and confirms it with a command id", async () => {
    const user = userEvent.setup();
    const { bodies, onChanged } = renderPanel(scheduled());

    expect(screen.getByRole("heading", { name: "Visit: Mon 16.11.26, 09:00–11:00" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirm" }));

    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(bodies).toHaveLength(1);
    expect(bodies[0]).toMatchObject({ assignment_id: "as-1", response: "CONFIRMED" });
    expect(typeof bodies[0].client_command_id).toBe("string");
    expect(bodies[0]).not.toHaveProperty("preferred_start_at");
  });

  it("“Can't make it” needs a new window before anything is sent", async () => {
    const user = userEvent.setup();
    const { fetchMock, bodies, onChanged } = renderPanel(scheduled());

    await user.click(screen.getByRole("button", { name: "Can't make it" }));
    await user.click(screen.getByRole("button", { name: "Ask for this time" }));
    expect(await screen.findByText("Give the start of the time that suits you")).toBeInTheDocument();
    expect(screen.getByText("Give the end of the time that suits you")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();

    // Tuesday 17.11.26, 14:00-17:00 local = 08:00-11:00 UTC.
    await user.type(screen.getByLabelText(/Suits me from/, { selector: "#visit-window-start" }), "171126");
    await user.type(screen.getByLabelText("Suits me from, hours (24 h)"), "1400");
    await user.type(screen.getByLabelText(/Suits me until/, { selector: "#visit-window-end" }), "171126");
    await user.type(screen.getByLabelText("Suits me until, hours (24 h)"), "1700");
    await user.type(screen.getByLabelText("Comment (optional)"), "The cafe opens at 11:00");
    await user.click(screen.getByRole("button", { name: "Ask for this time" }));

    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(bodies[0]).toMatchObject({
      assignment_id: "as-1",
      response: "CANNOT_ATTEND",
      preferred_start_at: "2026-11-17T08:00:00.000Z",
      preferred_end_at: "2026-11-17T11:00:00.000Z",
      comment: "The cafe opens at 11:00",
    });
  });

  it("an end before the start is refused in the form", async () => {
    const user = userEvent.setup();
    const { fetchMock } = renderPanel(scheduled());
    await user.click(screen.getByRole("button", { name: "Can't make it" }));
    await user.type(screen.getByLabelText(/Suits me from/, { selector: "#visit-window-start" }), "171126");
    await user.type(screen.getByLabelText("Suits me from, hours (24 h)"), "1700");
    await user.type(screen.getByLabelText(/Suits me until/, { selector: "#visit-window-end" }), "171126");
    await user.type(screen.getByLabelText("Suits me until, hours (24 h)"), "1400");
    await user.click(screen.getByRole("button", { name: "Ask for this time" }));
    expect(await screen.findByText("The end must be after the start")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows the answer already given, and no buttons once the server stops allowing it", () => {
    const req = scheduled({
      current_assignment: {
        ...VISIT,
        customer_response: {
          response: "CANNOT_ATTEND",
          responded_at: "2026-11-14T10:00:00Z",
          window_start_at: "2026-11-17T08:00:00Z",
          window_end_at: "2026-11-17T11:00:00Z",
          comment: null,
        },
      },
    });
    renderPanel(req, false);
    expect(screen.getByTestId("visit-answer")).toHaveTextContent("You asked to reschedule: Tue 17.11.26, 14:00–17:00.");
    expect(screen.queryByRole("button", { name: "Can't make it" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Change the time/ })).not.toBeInTheDocument();
  });

  it("renders nothing without a planned visit", () => {
    renderPanel(requestDetail({ status: "TRIAGED" }));
    expect(screen.queryByRole("heading", { name: /Visit:/ })).not.toBeInTheDocument();
  });
});
