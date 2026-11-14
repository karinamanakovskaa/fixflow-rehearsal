import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { RequestDetail } from "@/lib/types";
import { page, requestDetail } from "@/test/fixtures";
import { jsonResponse, renderWithSession, routeFetch } from "@/test/utils";

import { RequestDetailView } from "./RequestDetailView";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/requests/r-1111111-aaaa",
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({ id: "r-1111111-aaaa" }),
}));

function serve(detail: RequestDetail) {
  vi.stubGlobal(
    "fetch",
    vi.fn(
      routeFetch({
        "GET /requests/r-1111111-aaaa": () => jsonResponse(200, detail),
        "GET /requests/r-1111111-aaaa/estimates": () => jsonResponse(200, page([])),
        "GET /requests/r-1111111-aaaa/notes": () => jsonResponse(200, page([])),
        "GET /categories": () => jsonResponse(200, page([])),
      }),
    ),
  );
}

const VISIT = {
  id: "a-1",
  technician_id: "t-1",
  technician_name: "Timur Technician",
  start_at: "2026-11-12T04:00:00Z",
  end_at: "2026-11-12T06:00:00Z",
  status: "COMPLETED",
};

describe("request detail (customer)", () => {
  it("a completed request shows the last visit instead of 'Not scheduled yet'", async () => {
    serve(requestDetail({ status: "COMPLETED", current_assignment: null, last_visit: VISIT }));
    renderWithSession(<RequestDetailView />);
    const label = await screen.findByText("Technician visit");
    const value = label.nextElementSibling as HTMLElement;
    expect(value).toHaveTextContent("Timur Technician, 12 Nov 2026, 10:00 – 12:00 · Completed");
    expect(screen.queryByText("Not scheduled yet")).not.toBeInTheDocument();
  });

  it("without any visit it still says 'Not scheduled yet'", async () => {
    serve(requestDetail({ status: "SUBMITTED", current_assignment: null, last_visit: null }));
    renderWithSession(<RequestDetailView />);
    expect(await screen.findByText("Not scheduled yet")).toBeInTheDocument();
  });

  it("shows the priority change made by the dispatcher in the history", async () => {
    serve(
      requestDetail({
        timeline: [
          {
            at: "2026-11-10T05:00:00Z",
            kind: "PRIORITY_CHANGED",
            actor_name: "Daniyar Dispatch",
            summary: "Priority changed: Normal → High",
            details: { from: "Normal", to: "High" },
          },
        ],
      }),
    );
    renderWithSession(<RequestDetailView />);
    const entry = await screen.findByText(/Priority changed: Normal → High/);
    expect(entry.closest("ol")).toBeInTheDocument();
    expect(screen.getByText("History")).toBeInTheDocument();
  });

  it("says '1 working hour', not '1 working hours'", async () => {
    const base = requestDetail();
    serve(requestDetail({ sla: { ...base.sla, budget_seconds: 3600 } }));
    renderWithSession(<RequestDetailView />);
    expect(await screen.findByText("1 working hour")).toBeInTheDocument();
    expect(within(document.body).queryByText("1 working hours")).not.toBeInTheDocument();
  });
});
