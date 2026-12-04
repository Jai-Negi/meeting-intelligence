"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, isNetworkError } from "../../_lib/api";
import { keepDraft, keptDraft } from "../../_lib/email-drafts";
import { sentence } from "../../_lib/format";
import type { EmailDraft } from "../../_lib/types";

type Fetcher = (signal: AbortSignal) => Promise<EmailDraft>;

function explain(err: unknown): string {
  if (err instanceof ApiError) {
    return err.status === 409 ? "This meeting has not finished processing yet." : sentence(err.message);
  }
  return isNetworkError(err) ? "Could not reach the server." : "Could not draft the email.";
}

/**
 * The draft lives here, in memory only. A failed request never touches the
 * text on screen, and a replaced draft can be brought back until the person
 * next edits the new one.
 */
export function useEmail(fetchDraft: Fetcher, initial: EmailDraft | null, meetingId?: string) {
  const [restored] = useState(() => (meetingId ? keptDraft(meetingId) : undefined));
  const [draft, setDraft] = useState<EmailDraft | null>(restored?.draft ?? initial);
  const [base, setBase] = useState<EmailDraft | null>(restored?.base ?? initial);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [previous, setPrevious] = useState<EmailDraft | null>(null);
  const ctrl = useRef<AbortController | null>(null);
  const [ready, setReady] = useState(0);

  useEffect(() => () => ctrl.current?.abort(), []);

  // Kept in memory for this tab, so an in-app move to another page and back does not lose edits.
  useEffect(() => {
    if (meetingId && draft && base) keepDraft(meetingId, { draft, base });
  }, [meetingId, draft, base]);

  const dirty = !!draft && !!base && (draft.subject !== base.subject || draft.body !== base.body);

  const request = useCallback(async () => {
    if (ctrl.current) return;
    const mine = new AbortController();
    ctrl.current = mine;
    setLoading(true);
    setError(null);
    try {
      const next = await fetchDraft(mine.signal);
      if (mine.signal.aborted) return;
      if (draft) setPrevious(draft);
      setDraft(next);
      setBase(next);
      setReady((n) => n + 1);
    } catch (err) {
      if (!mine.signal.aborted) setError(explain(err));
    } finally {
      if (ctrl.current === mine) ctrl.current = null;
      if (!mine.signal.aborted) setLoading(false);
    }
  }, [fetchDraft, draft]);

  const stop = useCallback(() => {
    ctrl.current?.abort();
    ctrl.current = null;
    setLoading(false);
  }, []);

  const undo = useCallback(() => {
    if (!previous) return;
    setDraft(previous);
    setBase(previous);
    setPrevious(null);
  }, [previous]);

  /** A person typing. The old draft is let go from then on. */
  const edit = useCallback((next: EmailDraft) => {
    setDraft(next);
    setPrevious(null);
  }, []);

  return { draft, edit, dirty, loading, error, previous, ready, request, stop, undo };
}
