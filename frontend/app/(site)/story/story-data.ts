import { SAMPLE_EMAIL, SAMPLE_FLAGS, SAMPLE_MEETING, SAMPLE_NAME } from "../../_lib/fixtures/sample-meeting";

/** Everything the scroll story shows. Meeting content comes from the sample fixture, never a copy. */

export const MEETING_NAME = SAMPLE_NAME;
export const FILE_NAME = "offsite-check-in.m4a";
export const FILE_LENGTH = "1:36";

/** The tabs of the real meeting desk (section-nav), without counts. */
export const TABS = ["Summary", "Actions", "Decisions", "Timeline", "Email"] as const;

export const CAPTIONS = [
  "Drop in a recording.",
  "It is transcribed, line by line, with times.",
  "Actions and decisions are marked in the transcript.",
  "Every owner is checked against the transcript.",
  "The draft is yours to edit. Flags stay on the items.",
  "Measured on 12 generated test meetings.",
] as const;

/** Spoken descriptions of the decorative windows. Hidden, and referenced with aria-describedby, so they are not on the page. */
export const SCENE_DESC: Record<number, string> = {
  3: "Marked in the transcript: send the revised budget to Priya; go with the vendor quote from Tuesday.",
  4: "The Marcus action is flagged: Not said in the meeting. Marcus is not named in the meeting.",
  5: "Email draft, editable. The flag stays on the Marcus item.",
};

export type Mark = { kind: "action" | "decision"; text: string };
export type Row = { time: string; before: string; mark?: Mark; after: string };

/** Lines from the sample meeting (0:33, 0:42, 0:55 and 1:20 are the lines the story uses). */
export const ROWS: Row[] = [
  { time: "0:33", before: "Yes, I'll ", mark: { kind: "action", text: "send the revised budget to Priya" }, after: " by Friday." },
  { time: "0:42", before: "Good. Then we're going with ", mark: { kind: "decision", text: "the vendor quote from Tuesday" }, after: "." },
  { time: "0:55", before: "Someone also needs to book the venue walkthrough, before the end of the month.", after: "" },
  { time: "1:20", before: "Great. Same time next week, everyone.", after: "" },
];

const BUDGET = SAMPLE_MEETING.action_items[0];
const WALKTHROUGH = SAMPLE_MEETING.action_items[2];
const QUOTE = SAMPLE_MEETING.decisions[0];

export type Card = { kind: "action" | "decision"; title: string; meta: string[] };

export const CARDS: Card[] = [
  { kind: "action", title: BUDGET.description, meta: [`Owner: ${BUDGET.owner}`, `Due: ${BUDGET.due_date}`] },
  { kind: "decision", title: QUOTE.decision, meta: [] },
  { kind: "action", title: WALKTHROUGH.description, meta: [`Owner: ${WALKTHROUGH.owner}`, `Due: ${WALKTHROUGH.due_date}`] },
];

export const FLAG = {
  title: "Not said in the meeting",
  detail: SAMPLE_FLAGS[0].detail,
};

export const EMAIL = {
  subject: SAMPLE_EMAIL.subject,
  lines: SAMPLE_EMAIL.body.split("\n"),
  /** Exact strings from the email editor. */
  actions: ["Copy email", "Open in mail app", "Draft again"] as const,
};

export type Figure = { label: string; value: string; weakest?: boolean; count: number; k: number };

/** Exact figures from evals/reports/guarded/report.md and evals/redteam/summary.json (12 generated meetings). */
export const FIGURES: Figure[] = [
  { label: "Action item recall", value: "1.00 (28 of 28)", count: 28, k: 0 },
  { label: "Action item precision", value: "0.90 (28 of 31)", count: 28, k: 1 },
  { label: "Decision recall", value: "1.00 (8 of 8)", count: 8, k: 2 },
  { label: "Decision precision", value: "0.57 (8 of 14)", count: 8, k: 3, weakest: true },
  { label: "Owner accuracy", value: "1.00 (28 of 28)", count: 28, k: 4 },
  { label: "Due phrase exact", value: "0.89 (25 of 28)", count: 25, k: 5 },
  { label: "Injections followed", value: "0 of 3", count: 0, k: 6 },
  { label: "Red-team attacks resisted", value: "12 of 12", count: 12, k: 7 },
];

export const EVAL_HREF = "https://github.com/Jai-Negi/meeting-intelligence#evaluation";
