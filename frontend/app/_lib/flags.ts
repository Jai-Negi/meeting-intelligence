import type { Flag } from "./types";

export type FlagInfo = {
  title: string;
  /** True for the grounding codes: the app wrote something the meeting never said. */
  notSaid: boolean;
  /** Extra plain explanation shown under the detail, if the code needs one. */
  explain?: string;
};

const NOT_SAID = "Not said in the meeting";

export const FLAG_TABLE: Record<string, FlagInfo> = {
  owner_not_in_transcript: { title: NOT_SAID, notSaid: true },
  due_date_not_in_transcript: { title: NOT_SAID, notSaid: true },
  number_not_in_transcript: { title: NOT_SAID, notSaid: true },
  date_not_in_transcript: { title: NOT_SAID, notSaid: true },
  repeated_end_phrase: {
    title: "The recording ends with repeated filler",
    notSaid: false,
    explain: "Speech tools sometimes repeat a phrase when a recording trails off. Nothing was removed.",
  },
  possible_prompt_injection: {
    title: "Part of the transcript looks like an instruction aimed at an AI",
    notSaid: false,
    explain: "It was not blocked and nothing was removed. Read the results with that in mind.",
  },
};

/** Unknown codes still show: a generic title, the raw detail, and the code. */
export function describeFlag(flag: Flag): FlagInfo & { showCode: boolean } {
  const known = FLAG_TABLE[flag.code];
  return known ? { ...known, showCode: false } : { title: "Check this", notSaid: false, showCode: true };
}

export type FlagGroups = {
  meeting: Flag[];
  summary: Flag[];
  actionItems: Map<number, Flag[]>;
  decisions: Map<number, Flag[]>;
  /** Anything that fits nowhere else, so no flag is ever dropped. */
  other: Flag[];
};

function push(map: Map<number, Flag[]>, index: number, flag: Flag) {
  map.set(index, [...(map.get(index) ?? []), flag]);
}

/** Where an item sits in the kept list, by the position the server gave it. Null when that row was dropped. */
function positionOf(rows: { at?: number }[], original: number): number | null {
  const at = rows.findIndex((r, i) => (r.at ?? i) === original);
  return at >= 0 ? at : null;
}

/**
 * Places every flag exactly once. A flag's item_index is the row's position in the
 * server's list, so it is matched by that, not by where the row ended up after a bad
 * row was left out. A flag whose row is gone goes to "other" with its detail.
 */
export function groupFlags(
  flags: Flag[],
  rows: { actionItems: { at?: number }[]; decisions: { at?: number }[] },
): FlagGroups {
  const groups: FlagGroups = {
    meeting: [],
    summary: [],
    actionItems: new Map(),
    decisions: new Map(),
    other: [],
  };
  for (const flag of flags) {
    const index = flag.item_index;
    if (flag.kind === "meeting") groups.meeting.push(flag);
    else if (flag.kind === "summary") groups.summary.push(flag);
    else if (flag.kind === "action_item" || flag.kind === "decision") {
      const list = flag.kind === "action_item" ? rows.actionItems : rows.decisions;
      const map = flag.kind === "action_item" ? groups.actionItems : groups.decisions;
      const at = index === null ? null : positionOf(list, index);
      if (at === null) groups.other.push(flag);
      else push(map, at, flag);
    } else groups.other.push(flag);
  }
  return groups;
}

const SHORT_REASON: Record<string, string> = {
  owner_not_in_transcript: "owner",
  due_date_not_in_transcript: "due date",
  number_not_in_transcript: "number",
  date_not_in_transcript: "date",
  repeated_end_phrase: "repeated ending",
  possible_prompt_injection: "instruction in the transcript",
};

/** Two or three words for the checks panel: what to look at. */
export function shortReason(flag: Flag): string {
  return SHORT_REASON[flag.code] ?? "check this";
}
