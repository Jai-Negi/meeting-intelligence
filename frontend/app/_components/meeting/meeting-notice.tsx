import Link from "next/link";
import type { ReactNode } from "react";

import { sentence } from "../../_lib/format";
import { Button } from "../ui/button";

export const WRAP = "mx-auto max-w-[1360px] px-4 pt-4 pb-20 sm:px-6";

export function Notice({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mx-auto max-w-[640px] px-4 py-14 sm:px-6">
      <h1 tabIndex={-1} className="text-[1.75rem] leading-tight font-[650] outline-none">
        {title}
      </h1>
      {children}
    </div>
  );
}

export function MeetingGone() {
  return (
    <Notice title="This meeting no longer exists.">
      <p className="mt-2 text-ink-soft">It may have been deleted. The rest of your meetings are in the library.</p>
      <Button href="/app" variant="primary" className="mt-4">
        Back to your meetings
      </Button>
    </Notice>
  );
}

export function MeetingLoading() {
  return (
    <div className={WRAP} aria-busy="true">
      <h1 className="sr-only">Loading the meeting</h1>
      <div className="space-y-3" aria-hidden="true">
        <div className="h-8 w-1/2 rounded-[2px] bg-sunk" />
        <div className="h-4 w-1/3 rounded-[2px] bg-sunk" />
        <div className="mt-6 h-40 rounded-[2px] bg-sunk" />
      </div>
    </div>
  );
}

type Trouble = { fatal: { message: string } | null; serverError: { message: string } | null; onRetry: () => void };

/** The first answer never came. Says why, in plain words, and keeps trying behind the scenes. */
export function MeetingTrouble({ fatal, serverError, onRetry }: Trouble) {
  return (
    <Notice title="Could not load this meeting">
      <p role="alert" className="mt-2">
        {fatal
          ? sentence(fatal.message)
          : serverError
            ? `The server reported a problem: ${sentence(serverError.message)} We keep trying in the background.`
            : "The server did not answer. Check your connection; we keep trying in the background."}
      </p>
      <Button variant="primary" className="mt-4" onClick={onRetry}>
        Try again
      </Button>
      <p className="mt-4">
        <Link href="/app" className="font-semibold underline underline-offset-4">
          Back to your meetings
        </Link>
      </p>
    </Notice>
  );
}
