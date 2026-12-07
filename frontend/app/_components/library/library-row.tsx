"use client";

import Link from "next/link";
import { useState } from "react";

import { ApiError, retryMeeting } from "../../_lib/api";
import { relativeTime, sentence } from "../../_lib/format";
import { formatWhen, parseUtc } from "../../_lib/time";
import type { MeetingListItem } from "../../_lib/types";
import { StatusPill } from "../ui/status-pill";

type Props = {
  meeting: MeetingListItem;
  onDelete: (meeting: MeetingListItem) => void;
  onRetried: (id: string) => void;
};

const QUIET =
  "press relative z-10 inline-flex min-h-11 items-center gap-1.5 rounded-[4px] px-3 text-[0.9375rem] font-semibold text-ink-soft active:scale-[0.97]";

function Bin() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
      <path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8h5.8l.6-8" fill="none" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  );
}

/** The whole row opens the meeting (a stretched link). Delete and Try again sit above it. */
export function LibraryRow({ meeting, onDelete, onRetried }: Props) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const when = parseUtc(meeting.created_at);
  const known = !Number.isNaN(when.getTime());
  const name = meeting.filename || "Meeting";

  const retry = async () => {
    if (busy) return;
    setBusy(true);
    setProblem(null);
    try {
      await retryMeeting(meeting.job_id);
      onRetried(meeting.job_id);
    } catch (err) {
      setProblem(err instanceof ApiError ? sentence(err.message) : "Could not reach the server.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <li className="a-row">
      <div className="min-w-0">
        <Link
          href={`/app/meetings/${encodeURIComponent(meeting.job_id)}`}
          prefetch={false}
          className="a-clamp a-stretch text-[1.0625rem] font-semibold"
          dir="auto"
        >
          {name}
        </Link>
        <p className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[0.9375rem] text-ink-soft">
          {meeting.status !== "completed" && <StatusPill status={meeting.status} text={meeting.statusText} />}
          {known && (
            <span>
              {formatWhen(meeting.created_at)}
              <span aria-hidden="true"> · </span>
              {relativeTime(when)}
            </span>
          )}
        </p>
        {problem && (
          <p role="alert" className="relative z-10 mt-1.5 text-[0.9375rem] text-mark-unsaid-ink">
            {problem}
          </p>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-1">
        {meeting.status === "failed" && (
          <button type="button" className={QUIET} aria-disabled={busy} onClick={() => void retry()} aria-label={`Try again, ${name}`}>
            {busy ? "Starting" : "Try again"}
          </button>
        )}
        {meeting.status !== "processing" && (
          <button type="button" className={QUIET} aria-label={`Delete ${name}`} onClick={() => onDelete(meeting)}>
            <Bin />
            Delete
          </button>
        )}
      </div>
    </li>
  );
}
