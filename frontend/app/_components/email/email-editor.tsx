"use client";

import { useEffect, useId, useRef, useState } from "react";

import { copyText } from "../../_lib/clipboard";
import { useFlash } from "../../_lib/use-flash";
import { CopyLabel } from "../ui/copy-label";
import type { EmailDraft } from "../../_lib/types";
import { Button } from "../ui/button";
import { useAnnounce } from "../ui/toast";
import { ConfirmReplace, EmailError, RestoreNote } from "./email-notes";
import { useEmail } from "./use-email";

type Props = {
  fetchDraft: (signal: AbortSignal) => Promise<EmailDraft>;
  /** A canned draft for the sample, shown from the start. */
  initial?: EmailDraft;
  /** Set for the sample: drafting again is off, with this reason on screen. */
  disabledReason?: string;
  banner?: string;
  /** Says which inputs the draft had to go without, because their steps failed. */
  gap?: string | null;
  /** The meeting this draft belongs to, so an edited draft survives moving around the app. Not for the sample. */
  meetingId?: string;
};

export function EmailEditor({ fetchDraft, initial, disabledReason, banner, gap, meetingId }: Props) {
  const announce = useAnnounce();
  const [copied, flashCopied] = useFlash(1600);
  const email = useEmail(fetchDraft, initial ?? null, meetingId);
  const [confirming, setConfirming] = useState(false);
  const subjectId = useId();
  const bodyId = useId();
  const subjectNoteId = useId();
  const area = useRef<HTMLTextAreaElement>(null);
  const keep = useRef<HTMLButtonElement>(null);
  const subject = useRef<HTMLInputElement>(null);
  const again = useRef<HTMLButtonElement>(null);
  const { draft } = email;
  const subjectEmpty = !!draft && draft.subject.trim() === "";

  useEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [draft?.body]);

  useEffect(() => {
    if (confirming) keep.current?.focus();
  }, [confirming]);

  // A new draft arrived: say so, and put the cursor where editing starts.
  const { ready } = email;
  useEffect(() => {
    if (ready === 0) return;
    subject.current?.focus();
    announce("Draft ready", { visible: false });
  }, [ready, announce]);

  // Closing the tab would lose edits that are only in memory.
  const { dirty } = email;
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const askAgain = () => {
    if (email.dirty) setConfirming(true);
    else void email.request();
  };
  const closeConfirm = () => {
    setConfirming(false);
    again.current?.focus();
  };
  const copy = async () => {
    if (!draft) return;
    const ok = await copyText(`Subject: ${draft.subject}\n\n${draft.body}`);
    if (ok) flashCopied();
    announce(ok ? "Email copied" : "Copy failed, select the text and copy manually");
  };
  // Mail apps expect CRLF line breaks, and very long addresses are cut off, so a long email is copied instead.
  const mailto = draft
    ? `mailto:?subject=${encodeURIComponent(draft.subject)}&body=${encodeURIComponent(draft.body.replace(/\r?\n/g, "\r\n"))}`
    : "#";
  const tooLong = mailto.length > 1900;

  return (
    <div aria-busy={email.loading}>
      {banner && <p className="mb-3 rounded-[4px] border border-line bg-sunk p-3 text-[0.9375rem]">{banner}</p>}
      {gap && (
        <p className="mb-3 max-w-[70ch] rounded-[4px] border border-mark-unsaid-line bg-mark-unsaid p-3 text-[0.9375rem] text-mark-unsaid-ink">
          {gap}
        </p>
      )}
      {!draft ? (
        <div className="max-w-[60ch]">
          <p>
            Draft an email to the group from this meeting&rsquo;s action items and decisions. Drafting uses the AI provider
            and costs tokens.
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button variant="primary" aria-disabled={email.loading} onClick={() => !email.loading && void email.request()}>
              {email.loading ? "Drafting" : "Draft the email"}
            </Button>
            {email.loading && (
              <Button variant="quiet" onClick={email.stop}>
                Stop
              </Button>
            )}
          </div>
        </div>
      ) : (
        <div className="max-w-[70ch]">
          <div className="a-sheet">
            <div className="a-sheet-subject">
              <label htmlFor={subjectId} className="text-[0.875rem] font-semibold text-ink-soft">
                Subject
              </label>
              <input
                id={subjectId}
                ref={subject}
                type="text"
                autoComplete="off"
                value={draft.subject}
                onChange={(e) => email.edit({ ...draft, subject: e.target.value })}
                className="a-sheet-field font-semibold"
                readOnly={email.loading}
                aria-invalid={subjectEmpty || undefined}
                aria-describedby={subjectEmpty ? subjectNoteId : undefined}
              />
            </div>
            <label htmlFor={bodyId} className="sr-only">
              Body
            </label>
            <textarea
              id={bodyId}
              ref={area}
              rows={12}
              autoComplete="off"
              value={draft.body}
              onChange={(e) => email.edit({ ...draft, body: e.target.value })}
              className="a-sheet-field"
              readOnly={email.loading}
            />
            <div className="a-sheet-actions">
              <Button variant="primary" className="!min-h-11" onClick={() => void copy()}>
                <CopyLabel on={copied}>Copy email</CopyLabel>
              </Button>
              {tooLong ? (
                <span className="text-[0.875rem] text-ink-soft">Too long for a mail app link. Use Copy email.</span>
              ) : (
                <a
                  href={mailto}
                  className="press inline-flex min-h-11 items-center rounded-[4px] border border-line-strong bg-surface px-4 font-semibold active:scale-[0.97]"
                >
                  Open in mail app
                </a>
              )}
              <Button ref={again} variant="quiet" className="!min-h-11" disabled={!!disabledReason || email.loading} onClick={askAgain}>
                {email.loading ? "Drafting" : "Draft again"}
              </Button>
              {email.loading && (
                <Button variant="quiet" className="!min-h-11" onClick={email.stop}>
                  Stop
                </Button>
              )}
            </div>
          </div>
          {/* Always rendered (never display:none), so screen readers treat it as a live region and announce the message */}
          <p id={subjectNoteId} role="status" className={subjectEmpty ? "mt-1 text-[0.875rem] text-mark-unsaid-ink" : ""}>
            {subjectEmpty ? "Subject is empty." : ""}
          </p>
          <p className="mt-2 text-[0.875rem] text-ink-soft">
            Drafted by the app from this meeting. Check the names and dates before you send. Drafts are not saved anywhere. Your edits are
            kept only while this tab stays open, so copy or send the email before you close it.
          </p>
          {disabledReason && <p className="mt-2 text-[0.875rem] text-ink-soft">{disabledReason}</p>}
          {confirming && (
            <ConfirmReplace
              keepRef={keep}
              onKeep={closeConfirm}
              onReplace={() => {
                setConfirming(false);
                void email.request();
              }}
            />
          )}
          <RestoreNote previous={!!email.previous && !email.loading} onRestore={email.undo} />
        </div>
      )}
      {email.error && (
        <EmailError message={email.error} hasDraft={!!draft} onRetry={() => void email.request()} />
      )}
    </div>
  );
}
