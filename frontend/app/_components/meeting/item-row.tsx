import type { MouseEvent, ReactNode } from "react";

import { formatClock } from "../../_lib/time";
import type { Flag, MarkKind, Segment } from "../../_lib/types";
import { MergedFlagNote } from "../flag-note";
import { MARK_LABEL, MarkIcon, Marker } from "../ui/marker";
import type { SourceView } from "./use-source";

type Props = {
  id: string;
  kind: Exclude<MarkKind, "unsaid">;
  text: string;
  /** Grid classes for the row, so actions and decisions can have different columns. */
  columns: string;
  /** Cells that sit between the words and the button (owner, due, context). */
  children?: ReactNode;
  flags: Flag[];
  source: SourceView | null;
  segments: Segment[];
  onSource: () => void;
  onOpenTranscript: () => void;
  /** Flash the marker once after this many ms (results reveal). */
  delay?: number;
};

/** One result. Plain words until you point at it, focus it or pick it; then the highlighter. */
export function ItemRow({ id, kind, text, columns, children, flags, source, segments, onSource, onOpenTranscript, delay }: Props) {
  const open = source !== null;
  const click = (e: MouseEvent) => {
    if ((e.target as HTMLElement).closest("button, a, summary, input, select")) return;
    if (window.getSelection()?.toString()) return;
    onSource();
  };
  return (
    <li id={id} tabIndex={-1} className="a-item @container" data-selected={open || undefined} onClick={click}>
      <div className={`grid items-start gap-x-4 gap-y-1.5 ${columns}`}>
        <span aria-hidden="true" className="flex pt-[calc((1.0625rem*1.6-16px)/2)]">
          <MarkIcon kind={kind} className="!align-baseline text-ink-soft" />
        </span>
        <p className="col-start-2 text-[1.0625rem] leading-[1.6] font-medium [overflow-wrap:anywhere] @max-xl:col-end-[-1]">
          <span className="sr-only">{MARK_LABEL[kind]}: </span>
          <Marker kind={kind} bare rest flash={delay !== undefined} delay={delay}>
            {text}
          </Marker>
        </p>
        {children}
        <button
          type="button"
          aria-pressed={open}
          aria-label={`Likely source for: ${text}`}
          onClick={onSource}
          data-source-button={id}
          className="a-src press col-start-2 justify-self-start @max-xl:col-end-[-1] @xl:col-start-auto @xl:justify-self-end"
        >
          Likely source
        </button>
      </div>
      <MergedFlagNote flags={flags} settleMs={delay !== undefined ? delay + 200 : undefined} />
      {source && <SourceNote source={source} segments={segments} onOpenTranscript={onOpenTranscript} />}
    </li>
  );
}

function SourceNote({ source, segments, onOpenTranscript }: { source: SourceView; segments: Segment[]; onOpenTranscript: () => void }) {
  const { match } = source;
  if (!match) return <p className="a-source py-1 text-[0.9375rem] text-ink-faint">No likely source found</p>;
  const lines = segments.slice(match.from, match.to + 1);
  const timed = lines.some((s) => s.end > 0);
  return (
    <div className="a-source py-1">
      <p className="text-[0.8125rem] font-semibold text-ink-soft">
        Likely source{timed ? ` at ${formatClock(lines[0].start)}` : ""}
      </p>
      <blockquote className="said mt-1 border-l-[3px] border-primary pl-3 text-[1.0625rem] leading-[1.7] italic lg:hidden">
        {lines.map((s) => s.text).join(" ")}
      </blockquote>
      <button
        type="button"
        onClick={onOpenTranscript}
        className="a-link press mt-1 inline-flex min-h-11 items-center text-[0.9375rem] font-semibold underline underline-offset-4 active:scale-[0.97] lg:hidden"
      >
        Read it in the transcript
      </button>
    </div>
  );
}
