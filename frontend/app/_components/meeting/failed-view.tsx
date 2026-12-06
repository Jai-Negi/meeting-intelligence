"use client";

import Link from "next/link";
import { useState } from "react";

import { ApiError, retryMeeting } from "../../_lib/api";
import { sentence } from "../../_lib/format";
import { orderedSegments } from "../../_lib/segments";
import type { MeetingDetail } from "../../_lib/types";
import { Button } from "../ui/button";
import { Transcript } from "./transcript";

type Props = { id: string; detail: MeetingDetail; onRetried: () => void; onDelete: () => void };

/** Shows the server's reason as it was sent, then the ways forward. */
export function FailedView({ id, detail, onRetried, onDelete }: Props) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const error = detail.error ?? "No reason was given.";
  const audioGone = /audio file is no longer/i.test(error);
  const segments = orderedSegments(detail.segments, detail.text);

  const retry = async () => {
    if (busy) return;
    setBusy(true);
    setProblem(null);
    try {
      await retryMeeting(id);
      onRetried();
    } catch (err) {
      setProblem(err instanceof ApiError ? sentence(err.message) : "Could not reach the server. Nothing was changed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="max-w-[60ch]">
        <h2 className="text-[1.5rem] leading-tight font-semibold text-mark-unsaid-ink">This meeting could not be processed</h2>
        <pre className="mt-3 rounded-[4px] bg-sunk p-3 font-[inherit] text-[0.9375rem] break-words whitespace-pre-wrap">
          {error}
        </pre>
        {audioGone && (
          <p className="mt-3">
            The recording was removed from the server, so it cannot be tried again.{" "}
            <Link href="/app" className="font-semibold underline underline-offset-4">
              Upload the recording again
            </Link>
            .
          </p>
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          {!audioGone && (
            <Button variant="primary" aria-disabled={busy} onClick={() => void retry()}>
              {busy ? "Starting again" : "Try again"}
            </Button>
          )}
          <Button variant="quiet" onClick={onDelete}>
            Delete
          </Button>
        </div>
        {problem && (
          <p role="alert" className="mt-3 rounded-[4px] border border-mark-unsaid-line bg-mark-unsaid p-3 text-[0.9375rem] text-mark-unsaid-ink">
            {problem}
          </p>
        )}
      </div>
      {segments.length > 0 && (
        <div className="a-split-pane mt-8 max-w-[760px]">
          <Transcript
            segments={segments}
            language={detail.language}
            highlight={null}
            heading="Transcript (the recording was transcribed)"
          />
        </div>
      )}
    </div>
  );
}
