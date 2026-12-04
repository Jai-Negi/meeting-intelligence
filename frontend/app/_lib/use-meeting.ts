"use client";

import { useEffect, useState } from "react";

import { getMeeting, listMeetings } from "./api";
import { usePoll } from "./poll";
import type { MeetingDetail } from "./types";

const NAME_WAIT_MS = 1500;

type Info = { filename: string | null; createdAt: string | null };

/**
 * The detail response has no file name or upload time, so they come from the
 * list, asked for at the same time. A meeting that was only just uploaded may not be in the list yet, so
 * the lookup is tried again until it is found. Until then the name is null.
 */
export function useMeeting(id: string) {
  const poll = usePoll<MeetingDetail>((signal) => getMeeting(id, signal), {
    done: (d) => d.status !== "processing",
    signature: (d) => `${d.status}:${d.text !== null}`,
  });
  const [info, setInfo] = useState<Info>({ filename: null, createdAt: null });
  // The first lookup is over, so the page can be drawn once with its name in place
  const [settled, setSettled] = useState(false);
  const gone = poll.fatal?.status === 404;
  const found = info.filename !== null;

  useEffect(() => {
    if (gone || found) return;
    const ctrl = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let tries = 0;
    // A slow list must not hold the results back for long
    const patience = setTimeout(() => setSettled(true), NAME_WAIT_MS);
    const look = () => {
      listMeetings(ctrl.signal)
        .then((list) => {
          if (ctrl.signal.aborted) return;
          setSettled(true);
          const row = list.find((m) => m.job_id === id);
          if (row) setInfo({ filename: row.filename, createdAt: row.created_at });
          else if (++tries < 6) timer = setTimeout(look, 3000);
        })
        .catch(() => {
          if (ctrl.signal.aborted) return;
          setSettled(true);
          if (++tries < 6) timer = setTimeout(look, 3000);
        });
    };
    look();
    return () => {
      ctrl.abort();
      clearTimeout(timer);
      clearTimeout(patience);
    };
  }, [id, gone, found]);

  return {
    detail: settled ? poll.data : null,
    fatal: poll.fatal,
    failures: poll.failures,
    serverError: poll.serverError,
    loaded: poll.loaded && settled,
    filename: info.filename,
    createdAt: poll.data?.created_at ?? info.createdAt,
    reload: poll.reload,
    mutate: poll.mutate,
  };
}
