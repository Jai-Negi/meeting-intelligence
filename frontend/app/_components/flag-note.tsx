import { sentence } from "../_lib/format";
import { describeFlag } from "../_lib/flags";
import type { Flag } from "../_lib/types";
import { MarkIcon } from "./ui/marker";

/** A margin note: what the app could not find in the meeting, and why it matters. */
export function FlagNote({ flag }: { flag: Flag }) {
  const info = describeFlag(flag);
  return (
    <div
      role="note"
      className="mt-2 flex gap-2.5 rounded-[4px] border border-l-[3px] border-mark-unsaid-line border-l-mark-unsaid-ink bg-mark-unsaid px-3 py-2.5 text-[0.9375rem] leading-snug text-mark-unsaid-ink"
    >
      <MarkIcon kind="unsaid" className="mt-0.5 !text-mark-unsaid-ink" />
      <div className="min-w-0 [overflow-wrap:anywhere]">
        <p className="font-semibold">{info.title}</p>
        <p className="text-ink">{sentence(flag.detail)}</p>
        {info.explain && <p className="mt-1 text-ink-soft">{info.explain}</p>}
        {info.showCode && <p className="mt-1 text-[0.8125rem] text-ink-soft">Code: {flag.code}</p>}
      </div>
    </div>
  );
}

/** One note for an item, listing every reason it is flagged. */
/** `settleMs`: when set, the note settles into place after that many milliseconds, once an item has flashed. */
export function MergedFlagNote({ flags, settleMs }: { flags: Flag[]; settleMs?: number }) {
  if (flags.length === 0) return null;
  const infos = flags.map((f) => ({ flag: f, info: describeFlag(f) }));
  const allNotSaid = infos.every((i) => i.info.notSaid);
  return (
    <div
      role="note"
      className={`mt-2 flex gap-2.5 rounded-[4px] border border-l-[3px] border-mark-unsaid-line border-l-mark-unsaid-ink bg-mark-unsaid px-3 py-2.5 text-[0.9375rem] leading-snug${settleMs !== undefined ? " a-settle" : ""}`}
      style={settleMs !== undefined ? { animationDelay: `${settleMs}ms` } : undefined}
    >
      <MarkIcon kind="unsaid" className="mt-0.5 !text-mark-unsaid-ink" />
      <div className="min-w-0 [overflow-wrap:anywhere]">
        <p className="font-semibold text-mark-unsaid-ink">{allNotSaid ? "Not said in the meeting" : "Check this"}</p>
        <ul className="mt-0.5 space-y-0.5">
          {infos.map(({ flag, info }, i) => (
            <li key={`${flag.code}-${i}`}>
              {!allNotSaid && !info.notSaid && <strong className="font-semibold">{info.title}. </strong>}
              {sentence(flag.detail)}
              {info.showCode && <span className="text-[0.8125rem] text-ink-soft"> (Code: {flag.code})</span>}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
