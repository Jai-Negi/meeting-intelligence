"use client";

import { useId, useState, type MouseEvent } from "react";

import { describeFlag, shortReason, type FlagGroups } from "../../_lib/flags";
import { plural } from "../../_lib/format";
import { goTo } from "../../_lib/goto";
import type { StepName } from "../../_lib/partial";
import type { ActionItem, Decision, Flag } from "../../_lib/types";
import { FlagNote } from "../flag-note";
import { MarkIcon } from "../ui/marker";

type Props = {
  groups: FlagGroups;
  total: number;
  items: ActionItem[];
  decisions: Decision[];
  failed: Map<StepName, string>;
  onFollow: () => void;
};

const KIND: Record<Flag["kind"], string> = {
  meeting: "The whole meeting",
  action_item: "An action item",
  decision: "A decision",
  summary: "The summary",
};

function reasons(flags: Flag[]): string {
  return [...new Set(flags.map(shortReason))].join(", ");
}

function Link({ id, label, why, onFollow }: { id: string; label: string; why: string; onFollow: () => void }) {
  const go = (e: MouseEvent) => {
    e.preventDefault();
    onFollow();
    requestAnimationFrame(() => goTo(id));
  };
  return (
    <li>
      <a href={`#${id}`} onClick={go} className="flex min-h-11 flex-wrap items-center gap-x-2 py-1.5 [overflow-wrap:anywhere]">
        <span className="a-clamp font-medium underline underline-offset-4">{label}</span>
        <span className="text-[0.875rem] text-ink-soft">Check: {why}</span>
      </a>
    </li>
  );
}

/** One sentence that answers "what did we get", and the one place every flag is listed. */
export function ChecksPanel({ groups, total, items, decisions, failed, onFollow }: Props) {
  const panelId = useId();
  const injected = [...groups.meeting, ...groups.other].some((f) => f.code === "possible_prompt_injection");
  const [open, setOpen] = useState(injected);
  const a = failed.has("action items") ? "action items not extracted" : plural(items.length, "action item");
  const d = failed.has("decisions") ? "decisions not extracted" : plural(decisions.length, "decision");
  const first = groups.meeting[0];

  return (
    <div className="mb-4">
      <p className="text-[1.125rem] leading-snug font-semibold">
        {a}, {d},{" "}
        {total === 0 ? (
          "nothing to check"
        ) : (
          <button
            type="button"
            aria-expanded={open}
            aria-controls={panelId}
            onClick={() => setOpen((o) => !o)}
            className="a-link press inline-flex min-h-11 items-center text-mark-unsaid-ink underline decoration-2 underline-offset-4 active:scale-[0.97]"
          >
            {plural(total, "thing")} to check
          </button>
        )}
      </p>
      {first && (
        <p className="mt-0.5 flex gap-2 text-[0.9375rem] text-ink">
          <MarkIcon kind="unsaid" className="mt-0.5 !text-mark-unsaid-ink" />
          <span className="min-w-0 [overflow-wrap:anywhere]">
            <strong className="font-semibold">{describeFlag(first).title}.</strong>{" "}
            {groups.meeting.length > 1 ? `And ${groups.meeting.length - 1} more about the whole meeting.` : "Details are in the checks."}
          </span>
        </p>
      )}
      <div id={panelId} hidden={!open} className="mt-3 border-l-4 border-mark-unsaid-ink pl-4">
        {groups.meeting.map((f, i) => (
          <FlagNote key={`m${i}`} flag={f} />
        ))}
        <ul className="mt-2">
          {[...groups.actionItems].map(([i, f]) => (
            <Link key={`a${i}`} id={`action-${i}`} label={`Action: ${items[i].description}`} why={reasons(f)} onFollow={onFollow} />
          ))}
          {[...groups.decisions].map(([i, f]) => (
            <Link key={`d${i}`} id={`decision-${i}`} label={`Decision: ${decisions[i].decision}`} why={reasons(f)} onFollow={onFollow} />
          ))}
          {groups.summary.length > 0 && <Link id="summary" label="Summary" why={reasons(groups.summary)} onFollow={onFollow} />}
        </ul>
        {groups.other.map((f, i) => (
          <div key={`o${i}`} className="mt-3">
            <p className="text-[0.875rem] text-ink-soft">
              About: {KIND[f.kind]}
              {f.item_index === null ? "" : ` number ${f.item_index + 1}`}, which is not in the lists on this page
            </p>
            <FlagNote flag={f} />
          </div>
        ))}
      </div>
    </div>
  );
}
