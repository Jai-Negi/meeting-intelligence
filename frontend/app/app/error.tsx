"use client";

import Link from "next/link";

/** Shown inside the app shell when a page breaks. The header and your uploads are untouched. */
export default function AppError({ retry }: { error: Error & { digest?: string }; retry: () => void }) {
  return (
    <div className="mx-auto max-w-[640px] px-4 py-14 sm:px-6">
      <h1 tabIndex={-1} className="text-[1.75rem] leading-tight font-[650] outline-none">
        This page hit a problem
      </h1>
      <p className="mt-2 text-ink-soft">
        Nothing was lost on the server. Try again, and if it keeps happening, go back to your meetings.
      </p>
      <div className="mt-5 flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => retry()}
          className="press inline-flex min-h-12 items-center rounded-[4px] bg-primary px-5 font-semibold text-on-primary active:scale-[0.97]"
        >
          Try again
        </button>
        <Link
          href="/app"
          className="press inline-flex min-h-12 items-center rounded-[4px] border border-line-strong bg-surface px-5 font-semibold active:scale-[0.97]"
        >
          Back to your meetings
        </Link>
      </div>
    </div>
  );
}
