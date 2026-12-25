import { describe, expect, it } from "vitest";

import { emailGapNote, flagChecksOnly, parseFailedSteps, unknownRemainder } from "./partial";

const FLAG_RUN =
  "flag checks could not run: an unexpected error stopped them, so owners, dates and numbers were not checked against the transcript";
const FLAG_SAVE = "flag checks could not be saved: the results were saved without their flags";

describe("reading a partly failed meeting's error", () => {
  it("finds each failed step and its reason", () => {
    const failed = parseFailedSteps(
      "decisions could not be extracted: the AI service is busy, try again shortly; timeline could not be extracted: the AI service could not be reached",
    );
    expect([...failed.entries()]).toEqual([
      ["decisions", "the AI service is busy, try again shortly"],
      ["timeline", "the AI service could not be reached"],
    ]);
  });

  it("finds nothing in an empty error", () => {
    expect(parseFailedSteps(null).size).toBe(0);
    expect(unknownRemainder(null)).toBe("");
  });

  it("keeps whatever comes before the step entries", () => {
    expect(unknownRemainder(`${FLAG_RUN}; summary could not be extracted: x`)).toBe(FLAG_RUN);
  });
});

describe("the email note for missing inputs", () => {
  it("says nothing when the email had everything", () => {
    expect(emailGapNote(parseFailedSteps("timeline could not be extracted: x"))).toBeNull();
  });

  it("names one missing input", () => {
    expect(emailGapNote(parseFailedSteps("decisions could not be extracted: x"))).toBe(
      "Decisions could not be extracted for this meeting, so the email is written without them. Add anything missing before you send.",
    );
    expect(emailGapNote(parseFailedSteps("action items could not be extracted: x"))).toBe(
      "Action items could not be extracted for this meeting, so the email is written without them. Add anything missing before you send.",
    );
  });

  it("names both missing inputs", () => {
    expect(
      emailGapNote(parseFailedSteps("action items could not be extracted: x; decisions could not be extracted: y")),
    ).toBe(
      "Action items and decisions could not be extracted for this meeting, so the email is written without them. Add anything missing before you send.",
    );
  });
});

describe("a meeting whose only problem is the flag checks", () => {
  it("is recognised whether the checks did not run or were not saved", () => {
    expect(flagChecksOnly(FLAG_RUN)).toBe(true);
    expect(flagChecksOnly(FLAG_SAVE)).toBe(true);
  });

  it("is not that case when a step also failed or something else went wrong", () => {
    expect(flagChecksOnly(`${FLAG_RUN}; decisions could not be extracted: x`)).toBe(false);
    expect(flagChecksOnly(`${FLAG_SAVE}; the server restarted`)).toBe(false);
    expect(flagChecksOnly("the server restarted")).toBe(false);
    expect(flagChecksOnly(null)).toBe(false);
  });
});
