import { describe, expect, it } from "vitest";

import {
  formatDateText,
  maskDateText,
  maskTimeText,
  monthGrid,
  parseDateText,
  parseTimeText,
  splitLocalDateTime,
  yearRange,
} from "./dates";

const RANGE = { min: 2025, max: 2028 };

describe("date text", () => {
  it("allows the previous year up to two years ahead", () => {
    expect(yearRange(new Date(2026, 10, 14))).toEqual({ min: 2025, max: 2028 });
  });

  it("formats ISO dates as dd.mm.yy", () => {
    expect(formatDateText("2026-11-25")).toBe("25.11.26");
    expect(formatDateText("")).toBe("");
  });

  it("masks typing: the first number is always the day", () => {
    expect(maskDateText("25")).toBe("25");
    expect(maskDateText("251")).toBe("25.1");
    expect(maskDateText("251126")).toBe("25.11.26");
    expect(maskDateText("25.11.26")).toBe("25.11.26");
    expect(maskDateText("25.11.2026")).toBe("25.11.26");
    expect(maskDateText("2511269999")).toBe("25.11.26");
    expect(maskDateText("ab")).toBe("");
  });

  it("parses strict dd.mm.yy", () => {
    expect(parseDateText("25.11.26", RANGE)).toEqual({ ok: true, value: "2026-11-25" });
    expect(parseDateText("01.01.25", RANGE)).toEqual({ ok: true, value: "2025-01-01" });
    expect(parseDateText("29.02.28", RANGE)).toEqual({ ok: true, value: "2028-02-29" });
  });

  it("rejects impossible dates, a month first and years out of range", () => {
    expect(parseDateText("31.02.26", RANGE).ok).toBe(false);
    expect(parseDateText("29.02.26", RANGE).ok).toBe(false);
    expect(parseDateText("11.25.26", RANGE)).toEqual({ ok: false, error: "The month must be 01–12" });
    expect(parseDateText("25.11.29", RANGE)).toEqual({ ok: false, error: "The year must be between 2025 and 2028" });
    expect(parseDateText("25.11.24", RANGE).ok).toBe(false);
    expect(parseDateText("2026-11-25", RANGE).ok).toBe(false);
    expect(parseDateText("25.11", RANGE).ok).toBe(false);
  });
});

describe("time text", () => {
  it("masks and parses 24-hour time", () => {
    expect(maskTimeText("1330")).toBe("13:30");
    expect(maskTimeText("9")).toBe("9");
    expect(parseTimeText("13:30")).toEqual({ ok: true, value: "13:30" });
    expect(parseTimeText("00:00")).toEqual({ ok: true, value: "00:00" });
    expect(parseTimeText("23:59").ok).toBe(true);
    expect(parseTimeText("24:00").ok).toBe(false);
    expect(parseTimeText("12:60").ok).toBe(false);
    expect(parseTimeText("1:30 PM").ok).toBe(false);
  });

  it("splits a local date-time", () => {
    expect(splitLocalDateTime("2026-11-16T09:30")).toEqual(["2026-11-16", "09:30"]);
    expect(splitLocalDateTime("")).toEqual(["", ""]);
  });
});

describe("month grid", () => {
  it("starts on Monday and has six full weeks", () => {
    const grid = monthGrid(2026, 11); // 1 Nov 2026 is a Sunday
    expect(grid).toHaveLength(42);
    expect(grid[0]).toBe("2026-10-26");
    expect(grid[6]).toBe("2026-11-01");
    expect(grid).toContain("2026-11-30");
  });
});
