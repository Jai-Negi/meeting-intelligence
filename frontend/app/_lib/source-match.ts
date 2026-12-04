import type { Segment } from "./types";

// Finds the words in the transcript an item most likely came from. It is a
// word overlap guess, never proof, so callers label it "Likely source".

const STOPWORDS = new Set(
  (
    "the and for are but not you all any can had her was one our out has have this that with " +
    "from they will would there their what about which when your then them these those been " +
    "were into more some than also just over such only very should could may might must its " +
    "who how why where while does did doing being because after before again once here"
  ).split(" "),
);

export function tokenise(text: string): string[] {
  const seen = new Set<string>();
  for (const raw of text.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/)) {
    const digits = /\d/.test(raw);
    // Numbers matter ("40", "Q3"), so a token with a digit is kept however short.
    if ((raw.length < 3 && !digits) || STOPWORDS.has(raw)) continue;
    const stem = digits ? raw : raw.replace(/(?:ing|ed|s)$/, "");
    if (stem.length >= 2 || digits) seen.add(stem);
  }
  return [...seen];
}

export type SourceMatch = {
  /** First and last segment index of the match (the same for a single segment). */
  from: number;
  to: number;
  score: number;
};

function overlap(item: string[], segment: Set<string>): number {
  return item.filter((t) => segment.has(t)).length;
}

/**
 * Best segment (or pair of neighbours) by how much of the item it covers.
 * Returns null below the threshold: half the item's words, and at least three
 * distinct words (two when the item has fewer than four). Ties go to the
 * earliest segment.
 */
export function findLikelySource(itemText: string, segments: Segment[]): SourceMatch | null {
  const item = tokenise(itemText);
  if (item.length === 0 || segments.length === 0) return null;
  const sets = segments.map((s) => new Set(tokenise(s.text)));
  const need = item.length < 4 ? 2 : 3;

  type Candidate = SourceMatch & { hits: number };
  const candidates: Candidate[] = [];
  const consider = (from: number, to: number, words: Set<string>) => {
    const hits = overlap(item, words);
    candidates.push({ from, to, score: hits / item.length, hits });
  };
  sets.forEach((set, i) => consider(i, i, set));
  for (let i = 0; i + 1 < sets.length; i++) {
    consider(i, i + 1, new Set([...sets[i], ...sets[i + 1]]));
  }

  // Highest score wins; on a tie the earlier one stays because only a strictly better score replaces it.
  const found = candidates.reduce<Candidate | null>((best, c) => (!best || c.score > best.score ? c : best), null);
  if (!found || found.score < 0.5 || found.hits < need) return null;
  return { from: found.from, to: found.to, score: found.score };
}

/** When a transcript has no segments, split its text into sentences without times. */
export function segmentsFromText(text: string): Segment[] {
  return (text.match(/[^.!?]+[.!?]*/g) ?? [])
    .map((s) => s.trim())
    .filter(Boolean)
    .map((s) => ({ start: 0, end: 0, text: s }));
}
