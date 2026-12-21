import type { EmailDraft } from "./types";

type Kept = { draft: EmailDraft; base: EmailDraft };

// Edited email drafts for this tab, so moving to another page and back does not
// lose them. Memory only: nothing is stored on disk and a reload clears it.
const kept = new Map<string, Kept>();

export function keptDraft(meetingId: string): Kept | undefined {
  return kept.get(meetingId);
}

export function keepDraft(meetingId: string, value: Kept) {
  kept.set(meetingId, value);
}

/** Called when a meeting is deleted or processed again, so its draft goes with it. */
export function forgetDraft(meetingId: string) {
  kept.delete(meetingId);
}
