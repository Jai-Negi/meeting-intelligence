"use client";

import { useCallback, useState } from "react";

import { findLikelySource, type SourceMatch } from "../../_lib/source-match";
import type { Segment } from "../../_lib/types";
import { formatClock } from "../../_lib/time";
import { useAnnounce } from "../ui/toast";
import type { Highlight } from "./transcript";

export type SourceKind = "action" | "decision";
export type SourceView = { match: SourceMatch | null };
type Selection = { kind: SourceKind; index: number; match: SourceMatch | null; key: number };

/** Which item's likely source is showing, and the transcript lines it points at. */
export function useSource(segments: Segment[]) {
  const announce = useAnnounce();
  const [sel, setSel] = useState<Selection | null>(null);
  const [tick, setTick] = useState(0);
  const [jump, setJump] = useState<{ index: number; key: number } | null>(null);

  const toggle = useCallback(
    (kind: SourceKind, index: number, text: string) => {
      if (sel && sel.kind === kind && sel.index === index) {
        setSel(null);
        return;
      }
      const match = findLikelySource(text, segments);
      setJump(null);
      setSel({ kind, index, match, key: (sel?.key ?? 0) + 1 });
      setTick((t) => t + 1);
      const timed = match && segments[match.from].end > 0;
      announce(
        match
          ? `Likely source${timed ? ` at ${formatClock(segments[match.from].start)}` : ""} highlighted in the transcript`
          : "No likely source found",
        { visible: false },
      );
    },
    [sel, segments, announce],
  );

  const jumpTo = useCallback((index: number) => {
    setSel(null);
    setJump((j) => ({ index, key: (j?.key ?? 0) + 1 }));
    setTick((t) => t + 1);
  }, []);

  const highlight: Highlight | null = sel?.match
    ? { from: sel.match.from, to: sel.match.to, kind: sel.kind, key: sel.key }
    : jump
      ? { from: jump.index, to: jump.index, kind: "jump", key: jump.key }
      : null;

  const viewFor = (kind: SourceKind, index: number): SourceView | null =>
    sel && sel.kind === kind && sel.index === index ? { match: sel.match } : null;

  return { highlight, tick, toggle, jumpTo, viewFor, bump: () => setTick((t) => t + 1) };
}
