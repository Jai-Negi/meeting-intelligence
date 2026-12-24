export type StepName = "action items" | "timeline" | "decisions" | "summary";

const STEPS: StepName[] = ["action items", "timeline", "decisions", "summary"];
const ENTRY = /(action items|timeline|decisions|summary) could not be extracted:\s*/gi;

/**
 * A partly failed meeting carries "decisions could not be extracted: why;
 * timeline could not be ...". Reads which steps failed and the reason for each.
 */
export function parseFailedSteps(error: string | null): Map<StepName, string> {
  const failed = new Map<StepName, string>();
  if (!error) return failed;
  const hits = [...error.matchAll(ENTRY)];
  hits.forEach((hit, i) => {
    const name = STEPS.find((s) => s === hit[1].toLowerCase());
    if (!name) return;
    const from = (hit.index ?? 0) + hit[0].length;
    const to = i + 1 < hits.length ? (hits[i + 1].index ?? error.length) : error.length;
    failed.set(name, error.slice(from, to).replace(/;\s*$/, "").trim());
  });
  return failed;
}

/** Whatever the message says outside the known "step could not be extracted" entries, so nothing is hidden. */
export function unknownRemainder(error: string | null): string {
  if (!error) return "";
  const first = [...error.matchAll(ENTRY)][0];
  const rest = first ? error.slice(0, first.index ?? 0) : error;
  return rest.replace(/[;\s]+$/, "").trim();
}

export const STEP_LABEL: Record<StepName, string> = {
  "action items": "Action items",
  timeline: "Timeline",
  decisions: "Decisions",
  summary: "Summary",
};

/** The email is written from the action items and decisions. When either step failed, the draft is written without it, so say so. */
export function emailGapNote(failed: Map<StepName, string>): string | null {
  const inputs: StepName[] = ["action items", "decisions"];
  const missing = inputs.filter((step) => failed.has(step));
  if (missing.length === 0) return null;
  const parts = missing.join(" and ");
  const what = parts.charAt(0).toUpperCase() + parts.slice(1);
  return `${what} could not be extracted for this meeting, so the email is written without them. Add anything missing before you send.`;
}

// The server's wording when the checks on owners, dates and numbers did not run or were not saved
const FLAG_CHECKS = /^flag checks could not (?:run|be saved):[^;]*$/;

/** True when the only problem is that the flag checks did not finish: every part of the results is there. */
export function flagChecksOnly(error: string | null): boolean {
  return parseFailedSteps(error).size === 0 && FLAG_CHECKS.test(unknownRemainder(error));
}
