import { STEP_LABEL, unknownRemainder, type StepName } from "../../_lib/partial";

/** Shown when the meeting finished but some parts could not be written. */
export function PartialNotice({ failed, raw, unreadable = 0 }: { failed: Map<StepName, string>; raw: string | null; unreadable?: number }) {
  const other = unknownRemainder(raw);
  const names = [...failed.keys()].map((k) => STEP_LABEL[k]);
  return (
    <section aria-labelledby="partial-h" className="mb-5 rounded-[4px] border border-line bg-sunk p-4">
      <h2 id="partial-h" className="flex items-center gap-2 text-[1.0625rem] font-semibold">
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" focusable="false" className="shrink-0">
          <path d="M8 1.8 15 14H1Z" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" />
          <path d="M8 6v4" stroke="currentColor" strokeWidth="1.6" />
          <circle cx="8" cy="11.8" r="1" fill="currentColor" />
        </svg>
        {raw ? "Some parts could not be written" : "Some results could not be read"}
      </h2>
      <p className="mt-1">
        {names.length > 0
          ? `These parts are missing: ${names.join(", ")}. Everything else below is complete.`
          : raw
            ? "The meeting finished, but the server reported a problem."
            : "The rest of the results are shown as they arrived."}
      </p>
      {unreadable > 0 && (
        <p className="mt-2">
          Some results could not be read: {unreadable} {unreadable === 1 ? "entry was" : "entries were"} left out.
        </p>
      )}
      {other && (
        <p className="mt-2 text-[0.9375rem] [overflow-wrap:anywhere]">
          The server also said: <span className="font-semibold">{other}</span>
        </p>
      )}
      {raw && (
      <details className="mt-2">
        <summary className="inline-flex min-h-11 cursor-pointer items-center text-[0.9375rem] font-semibold underline underline-offset-4">
          What the server said
        </summary>
        <pre className="mt-1 rounded-[4px] bg-surface p-3 font-[inherit] text-[0.9375rem] break-words whitespace-pre-wrap">{raw}</pre>
      </details>
      )}
    </section>
  );
}
