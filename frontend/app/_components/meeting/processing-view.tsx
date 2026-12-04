"use client";

import { orderedSegments } from "../../_lib/segments";
import { formatClock } from "../../_lib/time";
import { useElapsed } from "../../_lib/use-elapsed";
import type { MeetingDetail } from "../../_lib/types";
import type { ReactNode } from "react";
import { Transcript } from "./transcript";

type Props = { detail: MeetingDetail; createdAt: string | null; reconnecting: boolean; serverMessage: string | null; header: ReactNode };

// An elapsed time older than this is not believable (a retried meeting keeps its first upload time).
const BELIEVABLE = 3 * 3600;

function Steps({ transcribing }: { transcribing: boolean }) {
  return (
    <ol className="flex flex-wrap gap-x-6 gap-y-1 text-[0.9375rem]">
      <li className={transcribing ? "font-semibold" : "text-ink-soft"} aria-current={transcribing ? "step" : undefined}>
        1 Transcribing
      </li>
      <li className={transcribing ? "text-ink-soft" : "font-semibold"} aria-current={transcribing ? undefined : "step"}>
        2 Analysing the transcript
      </li>
    </ol>
  );
}

/** Blank ruled lines: the transcript is on its way. Nothing here is a real line. */
function WaitingPane() {
  return (
    <section aria-label="Transcript, not ready yet" className="a-pane">
      <div className="a-pane-head">
        <h2 className="text-[1.125rem] font-semibold">Transcript</h2>
        <p className="mt-1 text-[0.875rem] text-ink-soft">The words appear here as soon as the recording is transcribed.</p>
      </div>
      <div className="a-pane-scroll a-ruled" aria-hidden="true">
        {Array.from({ length: 14 }, (_, i) => (
          <div key={i} className="a-rule" />
        ))}
      </div>
    </section>
  );
}

/** Two honest phases. There is no per-step progress to show, so none is invented. */
export function ProcessingView({ detail, createdAt, reconnecting, serverMessage, header }: Props) {
  const seconds = useElapsed(createdAt);
  const transcribing = detail.text === null;
  const segments = orderedSegments(detail.segments, detail.text);
  const believable = seconds <= BELIEVABLE;

  return (
    <div className="a-split">
      <div className="min-w-0">
        {header}
        <div className="max-w-[60ch]">
        <Steps transcribing={transcribing} />
        <h2 className="a-wait mt-4 text-[1.5rem] leading-tight font-semibold">
          <span>{transcribing ? "Transcribing the recording" : "Analysing the transcript"}</span>
        </h2>
        {believable && createdAt && (
          <p className="mt-2 clock text-[0.9375rem] text-ink-soft">
            Time so far: <strong className="font-semibold text-ink">{formatClock(seconds)}</strong>
          </p>
        )}
        {transcribing ? (
          <p className="mt-3">
            This usually takes a few minutes for long recordings. You can leave this page; the meeting will be in your
            list.
          </p>
        ) : (
          <p className="mt-3">
            The recording is transcribed. Action items, decisions, the timeline and the summary are being written
            together, so they all arrive at the same time. The transcript is here to read meanwhile.
          </p>
        )}
        {reconnecting && (
          <p role="status" className="mt-4 rounded-[4px] border border-line bg-sunk p-3 text-[0.9375rem]">
            {serverMessage
              ? `${serverMessage} We keep trying. Your meeting may still be processing.`
              : "Reconnecting. We lost touch with the server and are still trying. Your meeting keeps processing."}
          </p>
        )}
        {believable && seconds > 600 && (
          <p className="mt-4 text-[0.9375rem] text-ink-soft">
            Still working after {Math.floor(seconds / 60)} minutes. Long recordings can take a while.
          </p>
        )}
        </div>
      </div>
      <div className="a-split-pane">
        {transcribing ? (
          <WaitingPane />
        ) : (
          <div className="a-enter h-full">
            <Transcript segments={segments} language={detail.language} highlight={null} />
          </div>
        )}
      </div>
    </div>
  );
}
