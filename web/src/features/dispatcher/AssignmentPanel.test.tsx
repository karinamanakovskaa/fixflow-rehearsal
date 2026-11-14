import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { action, candidate, ORG_TZ, page, requestDetail } from "@/test/fixtures";
import { jsonResponse, membership, ORG_A, renderWithSession, routeFetch } from "@/test/utils";

import { AssignmentPanel, initialStart } from "./AssignmentPanel";

const dispatcher = membership("DISPATCHER");
const NOW = new Date("2026-11-16T03:10:00Z"); // 09:10 in Bishkek

const conflict = {
  error: {
    code: "ASSIGNMENT_CONFLICT",
    message: "The technician already has a visit at this time",
    details: { rejections: [{ code: "OVERLAPS_ASSIGNMENT", message: "Already has a visit 10:00–11:00", details: {} }] },
    request_id: "req-1",
  },
};

function renderPanel(mode: "assign" | "reschedule", routes: Parameters<typeof routeFetch>[0]) {
  const fetchMock = vi.fn(routeFetch(routes));
  vi.stubGlobal("fetch", fetchMock);
  const onChanged = vi.fn();
  const req =
    mode === "assign"
      ? requestDetail({ allowed_actions: [action("assign", { to_status: "SCHEDULED" })] })
      : requestDetail({
          status: "SCHEDULED",
          current_assignment: {
            id: "as-1",
            technician_id: "t-1",
            technician_name: "Azamat Technician",
            start_at: "2026-11-17T04:00:00Z",
            end_at: "2026-11-17T05:00:00Z",
            status: "SCHEDULED",
          },
        });
  renderWithSession(
    <AssignmentPanel
      orgId={ORG_A}
      request={req}
      timeZone={ORG_TZ}
      mode={mode}
      unassignAction={null}
      defaultDurationMinutes={90}
      onChanged={onChanged}
      onUnassign={vi.fn()}
      now={NOW}
    />,
    { membership: dispatcher, orgId: ORG_A },
  );
  return { fetchMock, onChanged };
}

const candidateCalls = (fetchMock: ReturnType<typeof vi.fn>) =>
  fetchMock.mock.calls.filter(([u]) => new URL(String(u)).pathname.endsWith("/candidates"));
const posts = (fetchMock: ReturnType<typeof vi.fn>) =>
  fetchMock.mock.calls.filter(([, init]) => (init as RequestInit | undefined)?.method === "POST");

describe("AssignmentPanel (SCHED-05)", () => {
  it("asks for candidates of the suggested slot and shows load and rejection reasons", async () => {
    const { fetchMock } = renderPanel("assign", {
      "GET /requests/r-1111111-aaaa/candidates": () =>
        jsonResponse(
          200,
          page([
            candidate(),
            candidate({
              technician_id: "t-2",
              full_name: "Bakyt Electrician",
              eligible: false,
              skill_names: ["Electrical"],
              missing_skills: ["Plumbing"],
              rejections: [{ code: "MISSING_SKILLS", message: "Missing skills: Plumbing", details: {} }],
            }),
          ]),
        ),
    });

    await screen.findByText("Azamat Technician");
    const url = new URL(String(candidateCalls(fetchMock)[0][0]));
    // Next full hour in Bishkek (10:00 = 04:00 UTC) and the category's 90 minutes.
    expect(url.searchParams.get("start_at")).toBe("2026-11-16T04:00:00.000Z");
    expect(url.searchParams.get("end_at")).toBe("2026-11-16T05:30:00.000Z");

    const bakyt = screen.getByText("Bakyt Electrician").closest("li") as HTMLElement;
    expect(within(bakyt).getByText("Missing skills: Plumbing")).toBeInTheDocument();
    expect(within(bakyt).getByText("Not available")).toBeInTheDocument();
    expect(within(bakyt).queryByRole("button")).not.toBeInTheDocument();
    const azamat = screen.getByText("Azamat Technician").closest("li") as HTMLElement;
    expect(within(azamat).getByText(/1 visit, 1 h that day · 3 visits, 4 h that week/)).toBeInTheDocument();
    expect(within(azamat).getByRole("button", { name: "Assign Azamat Technician" })).toBeInTheDocument();
    expect(screen.getByText("1 of 2 can take this slot")).toBeInTheDocument();
  });

  it("409 on assign: a clear message with the reason, and the candidate list is reloaded", async () => {
    const user = userEvent.setup();
    let round = 0;
    const { fetchMock, onChanged } = renderPanel("assign", {
      "GET /requests/r-1111111-aaaa/candidates": () => {
        round += 1;
        return jsonResponse(
          200,
          page([
            round === 1
              ? candidate()
              : candidate({
                  eligible: false,
                  rejections: [{ code: "OVERLAPS_ASSIGNMENT", message: "Already has a visit 10:00–11:00", details: {} }],
                }),
          ]),
        );
      },
      "POST /requests/r-1111111-aaaa/assignment": () => jsonResponse(409, conflict),
    });

    await user.click(await screen.findByRole("button", { name: "Assign Azamat Technician" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/just booked for an overlapping visit by someone else/);
    expect(alert).toHaveTextContent("Already has a visit 10:00–11:00");
    await waitFor(() => expect(candidateCalls(fetchMock)).toHaveLength(2));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Assign Azamat Technician" })).not.toBeInTheDocument());
    expect(onChanged).not.toHaveBeenCalled();

    // The command carried an Idempotency-Key, so a network retry cannot book twice.
    const headers = (posts(fetchMock)[0][1] as RequestInit).headers as Record<string, string>;
    expect(headers["Idempotency-Key"]).toMatch(/[0-9a-f-]{36}/);
  });

  it("a successful assign hands the fresh request to the page", async () => {
    const user = userEvent.setup();
    const fresh = requestDetail({ status: "SCHEDULED" });
    const { onChanged } = renderPanel("assign", {
      "GET /requests/r-1111111-aaaa/candidates": () => jsonResponse(200, page([candidate()])),
      "POST /requests/r-1111111-aaaa/assignment": () => jsonResponse(201, fresh),
    });
    await user.click(await screen.findByRole("button", { name: "Assign Azamat Technician" }));
    await waitFor(() => expect(onChanged).toHaveBeenCalledWith(fresh));
  });

  it("reschedule needs a reason before anything is sent", async () => {
    const user = userEvent.setup();
    const { fetchMock } = renderPanel("reschedule", {
      "GET /requests/r-1111111-aaaa/candidates": () => jsonResponse(200, page([candidate()])),
      "POST /requests/r-1111111-aaaa/assignment/reschedule": () => jsonResponse(200, requestDetail({ status: "SCHEDULED" })),
    });
    const button = await screen.findByRole("button", { name: "Move the visit to Azamat Technician" });
    // The form starts at the current visit (10:00 local on 17 Nov) with its length.
    expect(screen.getByLabelText("New start")).toHaveValue("17.11.26");
    expect(screen.getByLabelText("New start time (24 h)")).toHaveValue("10:00");
    expect(screen.getByLabelText("Duration")).toHaveValue("60");

    await user.click(button);
    expect(await screen.findByText(/Give a reason of at least 3 characters/)).toBeInTheDocument();
    expect(posts(fetchMock)).toHaveLength(0);

    await user.type(screen.getByLabelText(/Reason for the change/), "Customer asked for later");
    await user.click(button);
    await waitFor(() => expect(posts(fetchMock)).toHaveLength(1));
    const body = JSON.parse(String((posts(fetchMock)[0][1] as RequestInit).body));
    expect(body).toMatchObject({ technician_id: "t-1", reason: "Customer asked for later" });
  });
});

describe("default start of a new visit", () => {
  const SATURDAY = new Date("2026-11-14T07:00:00Z"); // Saturday 13:00 in Bishkek

  it("uses the server's next working slot instead of 'now' on a weekend", () => {
    const req = requestDetail({ default_visit_start: "2026-11-16T03:00:00Z" }); // Mon 09:00
    expect(initialStart(req, ORG_TZ, SATURDAY)).toBe("2026-11-16T09:00");
  });

  it("still prefers the customer's preferred time when it is ahead", () => {
    const req = requestDetail({
      default_visit_start: "2026-11-16T03:00:00Z",
      preferred_start_at: "2026-11-17T08:00:00Z",
    });
    expect(initialStart(req, ORG_TZ, SATURDAY)).toBe("2026-11-17T14:00");
  });

  it("shows the working slot in the form", async () => {
    vi.stubGlobal("fetch", vi.fn(routeFetch({ "GET /requests/r-1111111-aaaa/candidates": () => jsonResponse(200, page([candidate()])) })));
    renderWithSession(
      <AssignmentPanel
        orgId={ORG_A}
        request={requestDetail({
          default_visit_start: "2026-11-16T03:00:00Z",
          allowed_actions: [action("assign", { to_status: "SCHEDULED" })],
        })}
        timeZone={ORG_TZ}
        mode="assign"
        unassignAction={null}
        defaultDurationMinutes={60}
        onChanged={vi.fn()}
        onUnassign={vi.fn()}
        now={SATURDAY}
      />,
      { membership: dispatcher, orgId: ORG_A },
    );
    expect(screen.getByLabelText("Start")).toHaveValue("16.11.26");
    expect(screen.getByLabelText("Start time (24 h)")).toHaveValue("09:00");
    await waitFor(() => expect(screen.getByText("Azamat Technician")).toBeInTheDocument());
  });
});
