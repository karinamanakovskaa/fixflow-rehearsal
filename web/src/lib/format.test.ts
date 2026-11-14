import { describe, expect, it } from "vitest";

import { countWithUnit, plural } from "./format";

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
