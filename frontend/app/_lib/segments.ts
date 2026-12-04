import { segmentsFromText } from "./source-match";
import type { Segment } from "./types";

/** Segments in time order. With none, the text is split into sentences without times. */
export function orderedSegments(segments: Segment[], text: string | null): Segment[] {
  if (segments.length > 0) return [...segments].sort((a, b) => a.start - b.start);
  return text ? segmentsFromText(text) : [];
}

/** True when the segments carry real times (sentences from text do not). */
export function hasTimes(segments: Segment[]): boolean {
  return segments.some((s) => s.end > 0);
}

/** Index of the segment that is playing at this time. */
export function segmentAt(segments: Segment[], seconds: number): number {
  let found = 0;
  segments.forEach((s, i) => {
    if (s.start <= seconds) found = i;
  });
  return found;
}
