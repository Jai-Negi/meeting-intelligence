import type { CSSProperties, ReactNode } from "react";

import type { MarkKind } from "../../_lib/types";

export const MARK_LABEL: Record<MarkKind, string> = {
  action: "Action",
  decision: "Decision",
  unsaid: "Not said in the meeting",
};

/** The shape that goes with each colour, so colour is never the only cue. */
export function MarkIcon({ kind, className = "" }: { kind: MarkKind; className?: string }) {
  const common = {
    width: 16,
    height: 16,
    viewBox: "0 0 16 16",
    "aria-hidden": true,
    focusable: false,
    className: `inline-block shrink-0 align-[-0.15em] ${className}`,
  } as const;
  if (kind === "action") {
    return (
      <svg {...common}>
        <rect x="3.5" y="3.5" width="9" height="9" fill="currentColor" />
      </svg>
    );
  }
  if (kind === "decision") {
    return (
      <svg {...common}>
        <path d="M8 1.5 14.5 8 8 14.5 1.5 8Z" fill="currentColor" />
      </svg>
    );
  }
  return (
    <svg {...common}>
      <path d="M8 1.8 15 14H1Z" fill="currentColor" />
      <path d="M8 6v4" stroke="var(--mark-unsaid)" strokeWidth="1.8" />
      <circle cx="8" cy="11.8" r="1" fill="var(--mark-unsaid)" />
    </svg>
  );
}

type MarkerProps = {
  kind: MarkKind;
  children: ReactNode;
  /** Sweep the fill in after this many milliseconds. Leave out for a static mark. */
  delay?: number;
  /** Length of the sweep. The hero uses 520, interface uses 240. */
  sweepMs?: number;
  /** Results rows: no fill at rest, filled on hover, focus or selection, or flashed once. */
  rest?: boolean;
  flash?: boolean;
  /** Lay the fill across wrapped lines as one stroke. */
  stroke?: boolean;
  /** Leave out the shape and the hidden label, when the surrounding row already carries them. */
  bare?: boolean;
};

/** Words a person said (or the app wrote) with a highlighter over them. */
export function Marker({ kind, children, delay, sweepMs, stroke, bare, rest, flash }: MarkerProps) {
  const sweeping = delay !== undefined && !flash;
  const style = sweeping
    ? ({ "--delay": `${delay}ms`, ...(sweepMs ? { "--sweep-ms": `${sweepMs}ms` } : {}) } as CSSProperties)
    : undefined;
  return (
    <mark
      className={`mk mk-${kind}${sweeping ? " mk-sweep" : ""}${stroke ? " mk-stroke" : ""}${rest ? " mk-rest" : ""}${flash ? " mk-flash" : ""}`}
      style={flash ? ({ "--delay": `${delay ?? 0}ms` } as CSSProperties) : style}
    >
      {!bare && <span className="sr-only">{MARK_LABEL[kind]}: </span>}
      {!bare && <MarkIcon kind={kind} className="mr-[0.3em]" />}
      {children}
    </mark>
  );
}
