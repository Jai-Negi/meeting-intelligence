"use client";

import { useState } from "react";

import { ApiError, retryMeeting } from "../../_lib/api";
import { sentence } from "../../_lib/format";

/** Starts a meeting's processing again on the server. `problem` is a message to show when that fails. */
export function useRetry(id: string, onRetried: () => void) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const retry = async () => {
    if (busy) return;
    setBusy(true);
    setProblem(null);
    try {
      await retryMeeting(id);
    } catch (err) {
      setProblem(err instanceof ApiError ? sentence(err.message) : "Could not reach the server. Nothing was changed.");
      return;
    } finally {
      setBusy(false);
    }
    // Outside the try, so a problem on this page is not reported as the server's
    onRetried();
  };

  return { busy, problem, retry };
}
