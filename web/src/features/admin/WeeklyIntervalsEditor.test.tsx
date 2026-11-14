import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { intervalProblems, WeeklyIntervalsEditor } from "./WeeklyIntervalsEditor";

describe("WeeklyIntervalsEditor (ORG-02, SCHED-01)", () => {
  it("finds an interval that ends before it starts and overlapping intervals of one day", () => {
    const problems = intervalProblems([
      { key: "a", weekday: 0, start: "09:00", end: "13:00" },
      { key: "b", weekday: 0, start: "12:00", end: "18:00" },
      { key: "c", weekday: 1, start: "10:00", end: "09:00" },
      { key: "d", weekday: 2, start: "09:00", end: "12:00" },
      { key: "e", weekday: 2, start: "12:00", end: "18:00" }, // touching is fine: [start, end)
    ]);
    expect(problems).toEqual({
      b: "Overlaps the previous interval of this day.",
      c: "The end must be after the start.",
    });
  });

  it("blocks saving an overlapping interval and shows the reason next to it", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(
      <WeeklyIntervalsEditor
        idPrefix="t"
        initial={[{ weekday: 0, start_time: "09:00:00", end_time: "18:00:00" }]}
        saveLabel="Save"
        onSave={onSave}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Add interval on Monday" }));
    fireEvent.change(screen.getByLabelText("Monday interval 2 start"), { target: { value: "17:00" } });
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Overlaps the previous interval of this day.")).toBeInTheDocument();
    expect(screen.getByLabelText("Monday interval 2 start")).toHaveAttribute("aria-invalid", "true");
    expect(onSave).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("Monday interval 2 start"), { target: { value: "18:00" } });
    fireEvent.change(screen.getByLabelText("Monday interval 2 end"), { target: { value: "20:00" } });
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(onSave).toHaveBeenCalledWith([
      { weekday: 0, start_time: "09:00:00", end_time: "18:00:00" },
      { weekday: 0, start_time: "18:00:00", end_time: "20:00:00" },
    ]);
  });
});
