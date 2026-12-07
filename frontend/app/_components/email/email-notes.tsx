"use client";

import type { RefObject } from "react";

import { Button } from "../ui/button";

/** Asks before a new draft replaces edits. Esc or "Keep my edits" backs out. */
export function ConfirmReplace({
  keepRef,
  onKeep,
  onReplace,
}: {
  keepRef: RefObject<HTMLButtonElement | null>;
  onKeep: () => void;
  onReplace: () => void;
}) {
  return (
    <div
      role="group"
      aria-label="Replace your edits"
      className="mt-3 rounded-[4px] border border-line bg-sunk p-3"
      onKeyDown={(e) => {
        if (e.key === "Escape") onKeep();
      }}
    >
      <p className="font-semibold">Replace your edits with a new draft?</p>
      <div className="mt-2 flex flex-wrap gap-2">
        <button ref={keepRef} type="button" onClick={onKeep} className="press min-h-11 rounded-[4px] border border-line-strong bg-surface px-4 font-semibold active:scale-[0.97]">
          Keep my edits
        </button>
        <Button variant="quiet" className="!min-h-11" onClick={onReplace}>
          Replace with new draft
        </Button>
      </div>
    </div>
  );
}

/** Kept until the person edits the new draft. */
export function RestoreNote({ previous, onRestore }: { previous: boolean; onRestore: () => void }) {
  return (
    <div role="status">
      {previous && (
        <p className="mt-2 text-[0.9375rem]">
          A new draft replaced the old one.{" "}
          <button type="button" onClick={onRestore} className="inline-flex min-h-11 items-center font-semibold underline underline-offset-4">
            Restore previous draft
          </button>
        </p>
      )}
    </div>
  );
}

export function EmailError({ message, hasDraft, onRetry }: { message: string; hasDraft: boolean; onRetry: () => void }) {
  return (
    <div role="alert" className="mt-3 max-w-[70ch] rounded-[4px] border border-mark-unsaid-line bg-mark-unsaid p-3 text-[0.9375rem]">
      {/* The server's own message already says what failed. */}
      <p className="font-semibold text-mark-unsaid-ink">{message}</p>
      {hasDraft && <p className="text-ink-soft">The draft above has not been changed.</p>}
      <Button variant="primary" className="mt-2 !min-h-11" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}
