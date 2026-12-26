import { describe, expect, it } from "vitest";

import { formatClock, parseClock, parseUtc } from "./time";

describe("times", () => {
  it("reads a server time without a zone as UTC", () => {
    expect(parseUtc("2026-12-23T01:30:00").toISOString()).toBe("2026-12-23T01:30:00.000Z");
    expect(parseUtc("2026-12-23T01:30:00+11:00").toISOString()).toBe("2026-12-22T14:30:00.000Z");
    expect(parseUtc("2026-12-23T01:30:00Z").toISOString()).toBe("2026-12-23T01:30:00.000Z");
  });

  it("shows seconds as a clock", () => {
    expect(formatClock(0)).toBe("0:00");
    expect(formatClock(134.9)).toBe("2:14");
    expect(formatClock(3734)).toBe("1:02:14");
    expect(formatClock(-5)).toBe("0:00");
  });

  it("reads a clock back, and nothing else", () => {
    expect(parseClock("2:14")).toBe(134);
    expect(parseClock("1:02:14")).toBe(3734);
    expect(parseClock("2:75")).toBeNull();
    expect(parseClock("soon")).toBeNull();
    expect(parseClock(null)).toBeNull();
  });
});
