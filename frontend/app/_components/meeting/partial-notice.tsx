import { flagChecksOnly, STEP_LABEL, unknownRemainder, type StepName } from "../../_lib/partial";
import { Button } from "../ui/button";
import { useRetry } from "./use-retry";

type Retry = { id: string; onRetried: () => void };

/** Shown when the meeting finished but some parts could not be written. With `retry`, it offers to process the recording again. */
export function PartialNotice({
  failed,
  raw,
  unreadable = 0,
  retry,
}: {
  failed: Map<StepName, string>;
  raw: string | null;
  unreadable?: number;
  retry?: Retry;
}) {
  const unchecked = flagChecksOnly(raw) && unreadable === 0;
  // When the flag checks are the only problem, the message below already explains it
  const other = unchecked ? "" : unknownRemainder(raw);
  const names = [...failed.keys()].map((k) => STEP_LABEL[k]);
  return (
    <section aria-labelledby="partial-h" className="mb-5 rounded-[4px] border border-line bg-sunk p-4">
      <h2 id="partial-h" className="flex items-center gap-2 text-[1.0625rem] font-semibold">
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" focusable="false" className="shrink-0">
          <path d="M8 1.8 15 14H1Z" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" />
          <path d="M8 6v4" stroke="currentColor" strokeWidth="1.6" />
          <circle cx="8" cy="11.8" r="1" fill="currentColor" />
        </svg>
        {unchecked ? "The results were not checked" : raw ? "Some parts could not be written" : "Some results could not be read"}
      </h2>
      <p className="mt-1">
        {unchecked
          ? "Every part of the results is here, but the checks on owners, dates and numbers did not finish, so those were not compared with the transcript. Check them yourself before you rely on them."
          : names.length > 0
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
      {raw && retry && <ProcessAgain {...retry} />}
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

/** The server recorded a problem, so the whole recording can be processed again. That replaces these results. */
function ProcessAgain({ id, onRetried }: Retry) {
  const { busy, problem, retry } = useRetry(id, onRetried);
  return (
    <div className="mt-3">
      <p className="text-[0.9375rem]">Processing the recording again replaces everything shown here.</p>
      <Button variant="quiet" className="mt-2" aria-disabled={busy} onClick={() => void retry()}>
        {busy ? "Starting again" : "Process again"}
      </Button>
      {problem && (
        <p role="alert" className="mt-2 rounded-[4px] border border-mark-unsaid-line bg-mark-unsaid p-3 text-[0.9375rem] text-mark-unsaid-ink">
          {problem}
        </p>
      )}
    </div>
  );
}
