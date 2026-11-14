import { describe, expect, it } from "vitest";

import { countWithUnit, formatVisitWindow, plural } from "./format";

describe("plural", () => {
  it("uses the singular only for exactly one", () => {
    expect(plural(1, "request")).toBe("1 request");
    expect(plural(0, "request")).toBe("0 requests");
    expect(plural(2, "request")).toBe("2 requests");
    expect(plural(1, "entry", "entries")).toBe("1 entry");
    expect(plural(3, "entry", "entries")).toBe("3 entries");
  });

  it("turns a plural API unit into the right form", () => {
    expect(countWithUnit(1, "requests")).toBe("1 request");
    expect(countWithUnit(5, "requests")).toBe("5 requests");
  });
});

describe("formatVisitWindow", () => {
  it("shows the weekday, a dd.mm.yy date and the local times", () => {
    // 03:00-05:00 UTC = 09:00-11:00 in Bishkek (UTC+6).
    expect(formatVisitWindow("2026-11-16T03:00:00Z", "2026-11-16T05:00:00Z", "Asia/Bishkek")).toBe(
      "Mon 16.11.26, 09:00–11:00",
    );
  });

  it("shows both dates when the window crosses midnight in the zone", () => {
    expect(formatVisitWindow("2026-11-16T15:00:00Z", "2026-11-17T03:00:00Z", "Asia/Bishkek")).toBe(
      "Mon 16.11.26, 21:00 – Tue 17.11.26, 09:00",
    );
  });
});
