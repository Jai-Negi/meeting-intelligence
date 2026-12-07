import Link from "next/link";

import { Button } from "../ui/button";

export function LibrarySkeleton() {
  return (
    <div aria-hidden="true">
      <div className="mb-1 h-[1.3125rem]" />
      <ul className="border-y border-line">
        {[0, 1, 2].map((i) => (
          <li key={i} className="a-row min-h-[4.5rem] content-center">
            <div className="space-y-2">
              <div className="h-4 w-2/3 rounded-[2px] bg-sunk" />
              <div className="h-3.5 w-1/3 rounded-[2px] bg-sunk" />
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The list could not be loaded, or the server refused a refresh. Says why, and offers a retry. */
export function LibraryProblem({ message, hasList, onRetry }: { message: string; hasList: boolean; onRetry: () => void }) {
  return (
    <div role="alert" className={`rounded-[4px] border border-mark-unsaid-line bg-mark-unsaid p-4 ${hasList ? "mb-4" : ""}`}>
      <p className="font-semibold text-mark-unsaid-ink">{hasList ? "Could not refresh your meetings." : "Could not load your meetings."}</p>
      <p className="mt-0.5 text-[0.9375rem]">{message}</p>
      <p className="mt-1 text-[0.9375rem] text-ink-soft">{hasList ? "The list below is from a moment ago." : "Retrying in the background."}</p>
      <Button variant="primary" className="mt-3 !min-h-11" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}

export function LibraryEmpty({ unreadable }: { unreadable: number }) {
  if (unreadable > 0) {
    return (
      <div className="border-y border-line py-8">
        <p className="text-[1.0625rem] font-semibold">
          {unreadable} {unreadable === 1 ? "meeting" : "meetings"} could not be read.
        </p>
        <p className="mt-1 text-ink-soft">The server sent a list this page could not understand. Try again in a moment.</p>
      </div>
    );
  }
  return (
    <div className="border-y border-line py-8">
      <p className="text-[1.0625rem] font-semibold">No meetings yet.</p>
      <p className="mt-1 text-ink-soft">
        Upload one above, or see how results look in{" "}
        <Link href="/app/sample" className="font-semibold underline underline-offset-4">
          the sample meeting
        </Link>
        .
      </p>
    </div>
  );
}
