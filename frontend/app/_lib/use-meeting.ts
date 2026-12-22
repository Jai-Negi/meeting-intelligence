"use client";

import { getMeeting } from "./api";
import { usePoll } from "./poll";
import type { MeetingDetail } from "./types";

/** One meeting from the server, polled while it is processing. The detail carries its file name and upload time. */
export function useMeeting(id: string) {
  const poll = usePoll<MeetingDetail>((signal) => getMeeting(id, signal), {
    done: (d) => d.status !== "processing",
    signature: (d) => `${d.status}:${d.text !== null}`,
  });

  return {
    detail: poll.data,
    fatal: poll.fatal,
    failures: poll.failures,
    serverError: poll.serverError,
    loaded: poll.loaded,
    filename: poll.data?.filename || null,
    createdAt: poll.data?.created_at ?? null,
    reload: poll.reload,
    mutate: poll.mutate,
  };
}
