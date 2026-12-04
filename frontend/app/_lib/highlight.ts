import type { MarkKind } from "./types";

export type Phrase = { text: string; kind: MarkKind };
export type Part = { text: string; kind: MarkKind | null };

/**
 * Cuts a line of transcript into plain and marked parts. A phrase that does
 * not appear in the line is ignored, so a typo never hides words.
 */
export function splitByPhrases(line: string, phrases: Phrase[]): Part[] {
  const hits = phrases
    .map((p) => ({ ...p, at: line.indexOf(p.text) }))
    .filter((p) => p.at >= 0)
    .sort((a, b) => a.at - b.at);
  const parts: Part[] = [];
  let cursor = 0;
  for (const hit of hits) {
    if (hit.at < cursor) continue;
    if (hit.at > cursor) parts.push({ text: line.slice(cursor, hit.at), kind: null });
    parts.push({ text: hit.text, kind: hit.kind });
    cursor = hit.at + hit.text.length;
  }
  if (cursor < line.length) parts.push({ text: line.slice(cursor), kind: null });
  return parts;
}
