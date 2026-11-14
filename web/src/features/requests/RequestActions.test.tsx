import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { AllowedAction, RequestStatus } from "@/lib/types";

import { RequestActions } from "./RequestActions";

function transition(to: RequestStatus, extra: Partial<AllowedAction> = {}): AllowedAction {
  return { action: "transition", to_status: to, reason_required: false, note_required: false, photo_required: false, ...extra };
}
const addNote: AllowedAction = { action: "add_note", to_status: null, reason_required: false, note_required: false, photo_required: false };
const rate: AllowedAction = { action: "rate", to_status: null, reason_required: false, note_required: false, photo_required: false };

function renderActions(actions: AllowedAction[]) {
  const onTransition = vi.fn().mockResolvedValue(undefined);
  const onRate = vi.fn().mockResolvedValue(undefined);
  render(<RequestActions allowedActions={actions} isCustomer onTransition={onTransition} onRate={onRate} />);
  return { onTransition, onRate };
}

function buttonNames(): string[] {
  const group = screen.queryByRole("group", { name: "Actions" });
  if (!group) return [];
  return within(group).queryAllByRole("button").map((b) => b.textContent ?? "");
}

describe("RequestActions shows only what allowed_actions offers", () => {
  it("SUBMITTED: only Cancel", () => {
    renderActions([transition("CANCELED"), addNote]);
    expect(buttonNames()).toEqual(["Cancel request"]);
  });

  it("COMPLETED: close and rework, nothing else", () => {
    renderActions([transition("CLOSED"), transition("REOPENED", { reason_required: true }), addNote]);
    expect(buttonNames()).toEqual(["Accept and close", "Request rework"]);
  });

  it("CLOSED with `rate`: only Rate", () => {
    renderActions([rate]);
    expect(buttonNames()).toEqual(["Rate the work"]);
  });

  it("no actions: no buttons at all", () => {
    renderActions([]);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("hides completion (needs work photos from the mobile app)", () => {
    renderActions([transition("COMPLETED", { note_required: true, photo_required: true })]);
    expect(buttonNames()).toEqual([]);
  });

  it("rework requires a reason before anything is sent", async () => {
    const user = userEvent.setup();
    const { onTransition } = renderActions([transition("REOPENED", { reason_required: true })]);

    await user.click(screen.getByRole("button", { name: "Request rework" }));
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Request rework" }));
    expect(within(dialog).getByText(/Give a reason of at least 3 characters/)).toBeInTheDocument();
    expect(onTransition).not.toHaveBeenCalled();

    await user.type(within(dialog).getByLabelText(/Reason/), "Still leaking");
    await user.click(within(dialog).getByRole("button", { name: "Request rework" }));
    expect(onTransition).toHaveBeenCalledWith({
      to_status: "REOPENED",
      reason: "Still leaking",
      note: undefined,
      feedback: undefined,
    });
  });

  it("closing sends the optional rating together with the close", async () => {
    const user = userEvent.setup();
    const { onTransition } = renderActions([transition("CLOSED")]);

    await user.click(screen.getByRole("button", { name: "Accept and close" }));
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByLabelText("4 stars"));
    await user.type(within(dialog).getByLabelText(/Comment/), "Quick and clean");
    await user.click(within(dialog).getByRole("button", { name: "Accept and close" }));

    expect(onTransition).toHaveBeenCalledWith({
      to_status: "CLOSED",
      reason: undefined,
      note: undefined,
      feedback: { rating: 4, comment: "Quick and clean" },
    });
  });

  it("a server error keeps the dialog open with the typed text", async () => {
    const user = userEvent.setup();
    const onTransition = vi.fn().mockRejectedValue(new Error("boom"));
    render(
      <RequestActions
        allowedActions={[transition("REOPENED", { reason_required: true })]}
        isCustomer
        onTransition={onTransition}
        onRate={vi.fn()}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Request rework" }));
    const dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText(/Reason/), "Water on the floor");
    await user.click(within(dialog).getByRole("button", { name: "Request rework" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Something went wrong.");
    expect(within(dialog).getByLabelText(/Reason/)).toHaveValue("Water on the floor");
  });
});
