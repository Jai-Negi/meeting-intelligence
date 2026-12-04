import type { ActionItem, Decision, Flag } from "./types";

const CHECK_LABEL: Record<string, string> = {
  owner_not_in_transcript: "owner not said in the meeting",
  due_date_not_in_transcript: "due date not said in the meeting",
  number_not_in_transcript: "number not said in the meeting",
  date_not_in_transcript: "date not said in the meeting",
};

function checkNote(flags: Flag[]): string {
  const notes = flags.map((f) => CHECK_LABEL[f.code] ?? "check this");
  return notes.length ? ` [check: ${[...new Set(notes)].join(", ")}]` : "";
}

/** "- [ ] Description (Owner, due Friday)", omitting whatever is missing. */
export function actionItemLine(item: ActionItem, flags: Flag[] = []): string {
  const bits = [item.owner, item.due_date ? `due ${item.due_date}` : null].filter(Boolean);
  const tail = bits.length ? ` (${bits.join(", ")})` : "";
  return `- [ ] ${item.description}${tail}${checkNote(flags)}`;
}

/**
 * Plain text for pasting into a chat or a doc. Decisions come after a blank
 * line, only when asked for. Flagged items carry a trailing [check: ...].
 */
export function buildItemsText(
  items: ActionItem[],
  options: {
    decisions?: Decision[];
    includeDecisions?: boolean;
    itemFlags?: Map<number, Flag[]>;
    decisionFlags?: Map<number, Flag[]>;
  } = {},
): string {
  const lines = items.map((item, i) => actionItemLine(item, options.itemFlags?.get(i)));
  if (options.includeDecisions && options.decisions?.length) {
    const decisions = options.decisions.map(
      (d, i) => `Decision: ${d.decision}${checkNote(options.decisionFlags?.get(i) ?? [])}`,
    );
    return [...lines, ...(lines.length ? [""] : []), ...decisions].join("\n");
  }
  return lines.join("\n");
}

export function countLabel(count: number): string {
  return `Copied ${count} action ${count === 1 ? "item" : "items"}`;
}
