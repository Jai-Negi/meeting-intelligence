import { memo } from "react";

import { formatClock } from "../../_lib/time";
import { MarkIcon } from "../ui/marker";

export type RowMark = "action" | "decision" | "jump" | null;

type Props = {
  index: number;
  start: number;
  text: string;
  timed: boolean;
  mark: RowMark;
  markKey: number;
  /** The find text, only for rows that contain it. */
  query: string;
  /** Which occurrence of the find text in this row is the current one, or -1. */
  activeHit: number;
};

/** Counts how many times the find text appears in a line. */
export function countHits(text: string, query: string): number {
  if (!query) return 0;
  const lower = text.toLowerCase();
  const needle = query.toLowerCase();
  let n = 0;
  for (let at = lower.indexOf(needle); at >= 0; at = lower.indexOf(needle, at + needle.length)) n++;
  return n;
}

function pieces(text: string, query: string): { text: string; hit: number }[] {
  if (!query) return [{ text, hit: -1 }];
  const lower = text.toLowerCase();
  const needle = query.toLowerCase();
  const out: { text: string; hit: number }[] = [];
  let cursor = 0;
  let n = 0;
  for (let at = lower.indexOf(needle); at >= 0; at = lower.indexOf(needle, cursor)) {
    if (at > cursor) out.push({ text: text.slice(cursor, at), hit: -1 });
    out.push({ text: text.slice(at, at + needle.length), hit: n++ });
    cursor = at + needle.length;
  }
  if (cursor < text.length) out.push({ text: text.slice(cursor), hit: -1 });
  return out;
}

/** One line of what was said: time in sans, words in serif. A likely source also gets a shape, a rule and words. */
export const TranscriptRow = memo(function TranscriptRow({ index, start, text, timed, mark, markKey, query, activeHit }: Props) {
  const body = pieces(text, query).map((p, i) =>
    p.hit >= 0 ? (
      <u key={i} className="a-find" data-active={p.hit === activeHit ? "true" : undefined}>
        {p.text}
      </u>
    ) : (
      p.text
    ),
  );
  const source = mark === "action" || mark === "decision";
  return (
    <p
      id={`seg-${index}`}
      className={`a-seg said ${timed ? "" : "a-seg-bare"} ${mark ? "a-seg-hit" : ""}`}
      aria-current={mark ? "true" : undefined}
    >
      {timed && <span className="a-seg-time clock font-wrote">{formatClock(start)}</span>}
      <span className="min-w-0 [overflow-wrap:anywhere]">
        {source && (
          <>
            <span className="sr-only">Likely source of the selected {mark}: </span>
            <MarkIcon kind={mark} className="mr-1.5 text-ink" />
          </>
        )}
        {mark ? (
          <mark key={markKey} className={`mk mk-stroke mk-sweep ${mark === "jump" ? "mk-jump" : `mk-${mark}`}`}>
            {body}
          </mark>
        ) : (
          body
        )}
      </span>
    </p>
  );
});
