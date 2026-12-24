"use client";

import { useDeferredValue, useEffect, useId, useMemo, useRef, useState } from "react";

import { useScrolls } from "../../_lib/use-scrolls";

import { languageName, validLang } from "../../_lib/format";
import { scrollRowIntoView } from "../../_lib/motion";
import { hasTimes } from "../../_lib/segments";
import type { Segment } from "../../_lib/types";
import { MarkIcon } from "../ui/marker";
import { countHits, TranscriptRow, type RowMark } from "./transcript-row";

export type Highlight = { from: number; to: number; kind: Exclude<RowMark, null>; key: number };

type Props = {
  segments: Segment[];
  language: string | null;
  highlight: Highlight | null;
  /** Changes when the pane should scroll to the highlight, even for the same one. */
  scrollTick?: number;
  heading?: string;
  note?: string;
};

const BTN =
  "press inline-flex min-h-11 min-w-11 items-center justify-center rounded-[4px] border border-line-strong bg-surface px-2 text-[0.9375rem] font-semibold active:scale-[0.97]";

/** The source, always in view on a wide screen, with its own scroll and a find box. */
export function Transcript({ segments, language, highlight, scrollTick = 0, heading = "Transcript", note }: Props) {
  const scroller = useRef<HTMLDivElement>(null);
  const scrolls = useScrolls(scroller);
  const findId = useId();
  const [query, setQuery] = useState("");
  const [current, setCurrent] = useState(0);
  const deferred = useDeferredValue(query.trim());
  const timed = hasTimes(segments);

  const { hits, hitSegs } = useMemo(() => {
    const out: { seg: number; k: number }[] = [];
    const segs = new Set<number>();
    if (deferred) {
      segments.forEach((s, seg) => {
        const n = countHits(s.text, deferred);
        if (n > 0) segs.add(seg);
        for (let k = 0; k < n; k++) out.push({ seg, k });
      });
    }
    return { hits: out, hitSegs: segs };
  }, [segments, deferred]);
  const active = hits.length ? hits[Math.min(current, hits.length - 1)] : null;

  useEffect(() => {
    if (!highlight) return;
    scrollRowIntoView(scroller.current, document.getElementById(`seg-${highlight.from}`));
  }, [highlight, scrollTick]);

  useEffect(() => {
    if (!active) return;
    scrollRowIntoView(scroller.current, document.querySelector<HTMLElement>(`#seg-${active.seg} .a-find[data-active="true"]`));
  }, [active]);

  const step = (by: number) => hits.length && setCurrent((c) => (Math.min(c, hits.length - 1) + by + hits.length) % hits.length);

  return (
    <section aria-labelledby={`${findId}-h`} className="a-pane">
      <div className="a-pane-head">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3">
          <h2 id={`${findId}-h`} tabIndex={-1} data-transcript-heading className="text-[1.125rem] font-semibold">
            {heading}
          </h2>
          <p className="text-[0.8125rem] text-ink-soft">
            {languageName(language) ? `${languageName(language)}, ` : ""}
            {segments.length} {segments.length === 1 ? "line" : "lines"}
          </p>
        </div>
        {note && <p className="mt-1 text-[0.875rem] text-ink-soft">{note}</p>}
        <div className="mt-2 flex items-end gap-2">
          <div className="min-w-0 flex-1">
            <label htmlFor={findId} className="mb-1 block text-[0.8125rem] font-semibold">
              Find in the transcript
            </label>
            <input
              id={findId}
              type="search"
              autoComplete="off"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setCurrent(0);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  step(e.shiftKey ? -1 : 1);
                }
              }}
              className="a-input w-full"
            />
          </div>
          {hits.length > 0 && (
            <>
              <button type="button" className={BTN} onClick={() => step(-1)}>
                Previous
              </button>
              <button type="button" className={BTN} onClick={() => step(1)}>
                Next
              </button>
            </>
          )}
        </div>
        <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[0.8125rem] text-ink-soft">
          <span className="inline-flex items-center gap-1.5">
            {/* The same icon the marked line shows, so the two kinds are not told apart by colour alone */}
            <MarkIcon kind="action" className="text-ink" />
            <span className="a-swatch inline-block h-3 w-5 rounded-[2px] border border-mark-action-ink bg-mark-action" aria-hidden="true" />
            Source of an action item
          </span>
          <span className="inline-flex items-center gap-1.5">
            <MarkIcon kind="decision" className="text-ink" />
            <span className="a-swatch inline-block h-3 w-5 rounded-[2px] border border-mark-decision-ink bg-mark-decision" aria-hidden="true" />
            Source of a decision
          </span>
        </p>
        <p role="status" className={deferred ? "mt-1 text-[0.8125rem] text-ink-soft" : "sr-only"}>
          {deferred ? (hits.length ? `${Math.min(current, hits.length - 1) + 1} of ${hits.length} matches` : "No matches") : ""}
        </p>
      </div>
      <div
        ref={scroller}
        role="region"
        aria-label={`${heading} text`}
        tabIndex={scrolls ? 0 : undefined}
        lang={validLang(language)}
        className={`a-pane-scroll ${segments.length > 400 ? "a-long" : ""}`}
      >
        {segments.length === 0 && <p className="text-ink-soft">No transcript text yet.</p>}
        {segments.map((s, i) => {
          const marked = highlight && i >= highlight.from && i <= highlight.to;
          return (
            <TranscriptRow
              key={i}
              index={i}
              start={s.start}
              text={s.text}
              timed={timed}
              mark={marked ? highlight.kind : null}
              markKey={marked ? highlight.key : 0}
              query={hitSegs.has(i) ? deferred : ""}
              activeHit={active && active.seg === i ? active.k : -1}
            />
          );
        })}
      </div>
    </section>
  );
}
