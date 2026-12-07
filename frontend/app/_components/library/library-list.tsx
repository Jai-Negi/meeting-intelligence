"use client";

import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";

import { listMeetingPage } from "../../_lib/api";
import { forgetDraft } from "../../_lib/email-drafts";
import { groupByDay } from "../../_lib/group-days";
import { usePoll } from "../../_lib/poll";
import { DeleteDialog } from "./delete-dialog";
import { LibraryEmpty, LibraryProblem, LibrarySkeleton } from "./library-states";
import { LibraryRow } from "./library-row";

const SEARCH_FROM = 8;

/** The list of meetings. It refreshes every 5 seconds while any is processing. */
export function LibraryList() {
  const poll = usePoll(listMeetingPage, {
    done: (page) => !page.items.some((m) => m.status === "processing"),
    steps: [5000],
    signature: (page) => `${page.unreadable}|${page.items.map((m) => `${m.job_id}:${m.status}`).join(",")}`,
  });
  const [target, setTarget] = useState<{ id: string; name: string } | null>(null);
  const [query, setQuery] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const searchId = useId();
  const list = poll.data?.items ?? null;
  const unreadable = poll.data?.unreadable ?? 0;
  const { mutate, reload } = poll;

  // The upload panel asks for a fresh list when it cannot tell whether an upload landed.
  useEffect(() => {
    window.addEventListener("library:reload", reload);
    return () => window.removeEventListener("library:reload", reload);
  }, [reload]);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (list ?? []).filter((m) => !q || m.filename.toLowerCase().includes(q));
  }, [list, query]);

  const deleted = useCallback(
    (id: string) => {
      forgetDraft(id);
      mutate((p) => ({ ...p, items: p.items.filter((m) => m.job_id !== id) }));
      setTarget(null);
      // After the dialog has closed and handed focus back to a button that is gone.
      requestAnimationFrame(() => heading.current?.focus());
    },
    [mutate],
  );
  const retried = useCallback(
    (id: string) => {
      mutate((p) => ({ ...p, items: p.items.map((m) => (m.job_id === id ? { ...m, status: "processing" } : m)) }));
      reload();
    },
    [mutate, reload],
  );

  const trouble = poll.fatal
    ? poll.fatal.message
    : poll.serverError
      ? `The server reported a problem: ${poll.serverError.message}`
      : poll.failures >= (list ? 2 : 1)
        ? "The server did not answer. It may be starting up or offline."
        : null;

  return (
    <section aria-labelledby="library-h" aria-busy={!poll.loaded}>
      <h2 id="library-h" ref={heading} tabIndex={-1} className="mb-3 text-[1.25rem] font-semibold outline-none">
        Your meetings{list && list.length > 0 ? ` (${list.length})` : ""}
      </h2>

      {list && list.length > SEARCH_FROM && (
        <div className="mb-3">
          <label htmlFor={searchId} className="mb-1 block text-[0.8125rem] font-semibold">
            Search by file name
          </label>
          <input id={searchId} type="search" autoComplete="off" value={query} onChange={(e) => setQuery(e.target.value)} className="a-input w-full max-w-sm" />
        </div>
      )}

      {!poll.loaded && poll.failures < 1 && <LibrarySkeleton />}
      {trouble && <LibraryProblem message={trouble} hasList={!!list} onRetry={reload} />}
      {list && list.length === 0 && <LibraryEmpty unreadable={unreadable} />}
      {list && list.length > 0 && unreadable > 0 && (
        <p role="status" className="mb-3 text-[0.9375rem] text-mark-unsaid-ink">
          {unreadable} {unreadable === 1 ? "meeting" : "meetings"} could not be read and {unreadable === 1 ? "is" : "are"} not shown.
        </p>
      )}

      {list &&
        list.length > 0 &&
        groupByDay(shown).map((group) => (
          <div key={group.label} className="mb-5">
            <h3 className="mb-1 text-[0.875rem] font-semibold text-ink-soft">{group.label}</h3>
            <ul className="border-y border-line">
              {group.items.map((m) => (
                <LibraryRow key={m.job_id} meeting={m} onDelete={(meeting) => setTarget({ id: meeting.job_id, name: meeting.filename })} onRetried={retried} />
              ))}
            </ul>
          </div>
        ))}
      {list && list.length > 0 && shown.length === 0 && <p role="status" className="py-4 text-ink-soft">No meeting has that in its name.</p>}
      {list && list.length >= 200 && <p className="mt-3 text-[0.9375rem] text-ink-soft">Showing the latest 200.</p>}

      <DeleteDialog target={target} onClose={() => setTarget(null)} onDeleted={deleted} />
    </section>
  );
}
