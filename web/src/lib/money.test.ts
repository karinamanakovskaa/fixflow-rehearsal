import { describe, expect, it } from "vitest";

import { MAX_TYIYN, parseSomToTyiyn, tyiynToInput } from "./money";

describe("parseSomToTyiyn reads som as text, never as a float", () => {
  it.each([
    ["1500", 150000],
    ["1500.5", 150050],
    ["1500,50", 150050],
    ["1 500,50", 150050],
    ["0.05", 5],
    ["0", 0],
    ["0.1", 10],
    // 0.1 + 0.2 style float errors cannot happen: 2.675 som would round wrongly as a float.
    ["2.67", 267],
  ])("%s -> %d tyiyn", (input, expected) => {
    expect(parseSomToTyiyn(input)).toBe(expected);
  });

  it.each(["", "-5", "1.234", "abc", "1e3", "1,2,3", ".5", "5."])("rejects %j", (input) => {
    expect(parseSomToTyiyn(input)).toBeNull();
  });

  it("rejects amounts above the server limit", () => {
    expect(parseSomToTyiyn("100000000")).toBe(MAX_TYIYN);
    expect(parseSomToTyiyn("100000000.01")).toBeNull();
  });
});

describe("tyiynToInput", () => {
  it.each([
    [150050, "1500.50"],
    [150000, "1500"],
    [5, "0.05"],
    [0, "0"],
  ])("%d -> %s", (tyiyn, expected) => {
    expect(tyiynToInput(tyiyn)).toBe(expected);
    expect(parseSomToTyiyn(expected)).toBe(tyiyn);
  });
});
