import { describe, expect, it } from "vitest";

import { hasTimes, orderedSegments, segmentAt } from "./segments";

const seg = (start: number, end: number, text = "x") => ({ start, end, text });

describe("transcript segments", () => {
  it("puts segments in time order", () => {
    expect(orderedSegments([seg(5, 6, "b"), seg(0, 2, "a")], null).map((s) => s.text)).toEqual(["a", "b"]);
  });

  it("has nothing to show without segments or text", () => {
    expect(orderedSegments([], null)).toEqual([]);
  });

  it("splits plain text into lines without times", () => {
    const lines = orderedSegments([], "We ship on Friday. Lena owns the alert.");
    expect(lines.length).toBeGreaterThan(0);
    expect(hasTimes(lines)).toBe(false);
  });

  it("knows real times", () => {
    expect(hasTimes([seg(0, 2.5)])).toBe(true);
  });

  it("finds the line playing at a time", () => {
    const lines = [seg(0, 2), seg(2, 5), seg(5, 9)];
    expect(segmentAt(lines, 0)).toBe(0);
    expect(segmentAt(lines, 3)).toBe(1);
    expect(segmentAt(lines, 100)).toBe(2);
  });
});
