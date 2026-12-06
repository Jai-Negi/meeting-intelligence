"use client";

import { useId, useState } from "react";

import { buildItemsText, countLabel } from "../../_lib/copy-items";
import { copyText } from "../../_lib/clipboard";
import { useFlash } from "../../_lib/use-flash";
import { CopyLabel } from "../ui/copy-label";
import { plural } from "../../_lib/format";
import type { ActionItem, Decision, Flag, Segment } from "../../_lib/types";
import { MarkIcon, Marker } from "../ui/marker";
import { Button } from "../ui/button";
import { useAnnounce } from "../ui/toast";
import { ItemRow } from "./item-row";
import { Section, SectionEmpty } from "./section";
import type { SourceKind, SourceView } from "./use-source";

export const NO_OWNER = "\u0000none";

const COLUMNS = "grid-cols-[1.25rem_minmax(0,1fr)_minmax(0,1fr)] @xl:grid-cols-[1.25rem_minmax(0,1fr)_6.5rem_7.5rem_auto]";

type Props = {
  items: ActionItem[];
  decisions: Decision[];
  flags: Map<number, Flag[]>;
  decisionFlags: Map<number, Flag[]>;
  failedReason: string | undefined;
  unreadable?: number;
  segments: Segment[];
  owner: string;
  onOwner: (owner: string) => void;
  viewFor: (kind: SourceKind, index: number) => SourceView | null;
  onSource: (index: number, text: string) => void;
  onOpenTranscript: (index: number) => void;
  reveal: boolean;
};

function Tools({ items, decisions, flags, decisionFlags, owner, onOwner }: Pick<Props, "items" | "decisions" | "flags" | "decisionFlags" | "owner" | "onOwner">) {
  const announce = useAnnounce();
  const [copied, flashCopied] = useFlash(1600);
  const [withDecisions, setWithDecisions] = useState(false);
  const ownerId = useId();
  const owners = [...new Set(items.map((i) => i.owner).filter((o): o is string => !!o))];
  const hasNone = items.some((i) => !i.owner);

  const copy = async () => {
    const text = buildItemsText(items, { decisions, includeDecisions: withDecisions, itemFlags: flags, decisionFlags });
    const ok = await copyText(text);
    if (ok) flashCopied();
    announce(ok ? countLabel(items.length) : "Copy failed, select the text and copy manually");
  };

  return (
    <div className="flex flex-wrap items-end gap-x-4 gap-y-2">
      {owners.length + (hasNone ? 1 : 0) > 1 && (
        <div>
          <label htmlFor={ownerId} className="mb-1 block text-[0.8125rem] font-semibold">
            Owner
          </label>
          <select id={ownerId} value={owner} onChange={(e) => onOwner(e.target.value)} className="a-input max-w-[14rem]">
            <option value="">Everyone</option>
            {owners.map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
            {hasNone && <option value={NO_OWNER}>No owner named</option>}
          </select>
        </div>
      )}
      {decisions.length > 0 && (
        <label className="flex min-h-11 items-center gap-2 text-[0.9375rem]">
          <input type="checkbox" checked={withDecisions} onChange={(e) => setWithDecisions(e.target.checked)} className="size-5 accent-primary" />
          Include decisions
        </label>
      )}
      <Button variant="quiet" className="!min-h-11" onClick={() => void copy()}>
        <CopyLabel on={copied}>Copy action items</CopyLabel>
      </Button>
    </div>
  );
}

/** A cell marked as unsaid, with the triangle, when that very word was flagged. */
function Cell({ label, value, empty, flagged, first }: { label: string; value: string | null; empty: string; flagged: boolean; first?: boolean }) {
  return (
    <p className={`text-[0.9375rem] [overflow-wrap:anywhere] ${first ? "@max-xl:col-start-2" : ""}`}>
      <span className="text-ink-soft @xl:sr-only">{label}: </span>
      {value === null ? (
        <span className="text-ink-soft">{empty}</span>
      ) : flagged ? (
        <Marker kind="unsaid" bare>
          <MarkIcon kind="unsaid" className="mr-1 !text-mark-unsaid-ink" />
          {value}
        </Marker>
      ) : (
        value
      )}
    </p>
  );
}

export function ActionItems(props: Props) {
  const { items, flags, failedReason, unreadable, segments, owner, viewFor, onSource, onOpenTranscript, reveal } = props;
  const visible = items
    .map((item, index) => ({ item, index }))
    .filter(({ item }) => !owner || (owner === NO_OWNER ? !item.owner : item.owner === owner));
  const has = (index: number, code: string) => (flags.get(index) ?? []).some((f) => f.code === code);
  return (
    <Section id="actions" title="Action items" count={items.length} actions={items.length > 0 ? <Tools {...props} /> : undefined}>
      {items.length === 0 && (
        <SectionEmpty what="action items" failedReason={failedReason} unreadable={unreadable} none="No action items were found in this meeting." />
      )}
      {owner && <p className="mb-2 text-[0.9375rem] text-ink-soft">Showing {visible.length} of {plural(items.length, "item")}.</p>}
      {items.length > 0 && (
        <div className="@container">
          <div aria-hidden="true" className={`hidden gap-x-4 border-b border-line pb-1 text-[0.8125rem] font-semibold text-ink-soft @xl:grid ${COLUMNS}`}>
            <span />
            <span>Action</span>
            <span>Owner</span>
            <span>Due</span>
            <span className="w-[7.5rem]" />
          </div>
        </div>
      )}
      <ul className="a-items">
        {visible.map(({ item, index }) => (
          <ItemRow
            key={index}
            id={`action-${index}`}
            kind="action"
            text={item.description}
            columns={COLUMNS}
            flags={flags.get(index) ?? []}
            source={viewFor("action", index)}
            segments={segments}
            onSource={() => onSource(index, item.description)}
            onOpenTranscript={() => onOpenTranscript(index)}
            delay={reveal && index < 6 ? index * 60 : undefined}
          >
            <Cell first label="Owner" value={item.owner} empty="No owner named" flagged={has(index, "owner_not_in_transcript")} />
            <Cell label="Due" value={item.due_date} empty="No due date" flagged={has(index, "due_date_not_in_transcript")} />
          </ItemRow>
        ))}
      </ul>
    </Section>
  );
}
