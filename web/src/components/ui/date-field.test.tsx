import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { DateField, DateTimeField, TimeField } from "./date-field";

const NOW = new Date(2026, 10, 14, 13, 0); // Saturday 14 Nov 2026

function Controlled({ initial = "", onValue }: { initial?: string; onValue: (v: string) => void }) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <label htmlFor="d">Date</label>
      <DateField
        id="d"
        value={value}
        now={NOW}
        onChange={(v) => {
          setValue(v);
          onValue(v);
        }}
      />
    </>
  );
}

describe("DateField", () => {
  it("typing 25 first is the day, never the month", async () => {
    const onValue = vi.fn();
    render(<Controlled onValue={onValue} />);
    const input = screen.getByLabelText("Date");
    await userEvent.type(input, "251226");
    expect(input).toHaveValue("25.12.26");
    expect(onValue).toHaveBeenLastCalledWith("2026-12-25");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows an error for an invalid or out-of-range date and keeps the value empty", async () => {
    const onValue = vi.fn();
    render(<Controlled onValue={onValue} />);
    const input = screen.getByLabelText("Date");
    await userEvent.type(input, "310226");
    expect(screen.getByRole("alert")).toHaveTextContent("This day does not exist in that month");
    expect(onValue).toHaveBeenLastCalledWith("");
    expect(input).toHaveAttribute("aria-invalid", "true");
    await userEvent.clear(input);
    await userEvent.type(input, "010135");
    expect(screen.getByRole("alert")).toHaveTextContent("The year must be between 2025 and 2028");
  });

  it("warns about incomplete text on blur", async () => {
    render(<Controlled onValue={vi.fn()} />);
    await userEvent.type(screen.getByLabelText("Date"), "25");
    await userEvent.tab();
    expect(screen.getByRole("alert")).toHaveTextContent("dd.mm.yy");
  });

  it("shows an existing value as dd.mm.yy", () => {
    render(<Controlled initial="2026-11-20" onValue={vi.fn()} />);
    expect(screen.getByLabelText("Date")).toHaveValue("20.11.26");
  });

  it("picks a day in the pop-up calendar (Monday first, limited years)", async () => {
    const onValue = vi.fn();
    render(<Controlled initial="2026-11-20" onValue={onValue} />);
    await userEvent.click(screen.getByRole("button", { name: "Open calendar" }));
    const grid = screen.getByRole("grid", { name: "November 2026" });
    expect(grid.querySelector("th")).toHaveAttribute("abbr", "Monday");
    expect(screen.getByRole("button", { name: "14 November 2026" })).toHaveAttribute("aria-current", "date");
    const years = Array.from(screen.getByRole("combobox", { name: "Year" }).querySelectorAll("option")).map(
      (o) => o.textContent,
    );
    expect(years).toEqual(["2025", "2026", "2027", "2028"]);
    await userEvent.click(screen.getByRole("button", { name: "25 November 2026" }));
    expect(onValue).toHaveBeenLastCalledWith("2026-11-25");
    expect(screen.getByLabelText("Date")).toHaveValue("25.11.26");
    expect(screen.queryByRole("grid")).not.toBeInTheDocument();
  });

  it("moves through days with the arrow keys", async () => {
    const onValue = vi.fn();
    render(<Controlled initial="2026-11-30" onValue={onValue} />);
    await userEvent.click(screen.getByRole("button", { name: "Open calendar" }));
    screen.getByRole("button", { name: "30 November 2026" }).focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("grid", { name: "December 2026" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "1 December 2026" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    expect(onValue).toHaveBeenLastCalledWith("2026-12-01");
  });
});

describe("TimeField", () => {
  it("accepts 24-hour time only", async () => {
    const onChange = vi.fn();
    render(<TimeField id="t" aria-label="Time" value="" onChange={onChange} />);
    const input = screen.getByLabelText("Time");
    await userEvent.type(input, "1330");
    expect(input).toHaveValue("13:30");
    expect(onChange.mock.lastCall?.[0]).toBe("13:30");
    await userEvent.clear(input);
    await userEvent.type(input, "2500");
    expect(screen.getByRole("alert")).toHaveTextContent("00:00 and 23:59");
    expect(onChange.mock.lastCall?.[0]).toBe("");
  });
});

describe("DateTimeField", () => {
  it("gives a value only when date and time are both valid", async () => {
    const onChange = vi.fn();
    function Wrapper() {
      const [v, setV] = useState("");
      return (
        <>
          <label htmlFor="s">Start</label>
          <DateTimeField
            id="s"
            value={v}
            now={NOW}
            timeLabel="Start time"
            onChange={(x) => {
              setV(x);
              onChange(x);
            }}
          />
        </>
      );
    }
    render(<Wrapper />);
    await userEvent.type(screen.getByLabelText("Start"), "161126");
    // Only the date so far: the value is the typed text, which no form accepts as a date-time.
    expect(onChange).toHaveBeenLastCalledWith("16.11.26");
    await userEvent.type(screen.getByLabelText("Start time"), "0930");
    expect(onChange).toHaveBeenLastCalledWith("2026-11-16T09:30");
  });

  it("shows an outside value", () => {
    render(
      <DateTimeField id="s" aria-label="Start" timeLabel="Start time" value="2026-11-16T09:30" now={NOW} onChange={vi.fn()} />,
    );
    expect(screen.getByLabelText("Start")).toHaveValue("16.11.26");
    expect(screen.getByLabelText("Start time")).toHaveValue("09:30");
  });
});
