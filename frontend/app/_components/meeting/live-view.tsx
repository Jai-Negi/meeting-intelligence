"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { forgetDraft } from "../../_lib/email-drafts";
import { sentence } from "../../_lib/format";
import { formatWhen } from "../../_lib/time";
import { SITE_NAME } from "../../_lib/site";
import { orderedSegments } from "../../_lib/segments";
import { useMeeting } from "../../_lib/use-meeting";
import { DeleteDialog } from "../library/delete-dialog";
import { Button } from "../ui/button";
import { useAnnounce } from "../ui/toast";
import { Desk } from "./desk";
import { FailedView } from "./failed-view";
import { MeetingHeader } from "./meeting-header";
import { MeetingGone, MeetingLoading, MeetingTrouble, WRAP } from "./meeting-notice";
import { ProcessingView } from "./processing-view";

const BASE = SITE_NAME;

/** A meeting from the server: polls while it is processing, then shows the results. */
export function LiveView({ id }: { id: string }) {
  const router = useRouter();
  const announce = useAnnounce();
  const m = useMeeting(id);
  const [deleting, setDeleting] = useState(false);
  const [reveal, setReveal] = useState(false);
  const [restartedAt, setRestartedAt] = useState<string | null>(null);
  const lastPhase = useRef("");
  const focused = useRef(false);
  const { detail } = m;
  const name = m.filename ?? (m.createdAt ? `Meeting from ${formatWhen(m.createdAt)}` : "Meeting");
  const lost = m.fatal?.status === 404;
  const phase = !detail ? "" : detail.status === "processing" ? (detail.text === null ? "transcribing" : "analysing") : detail.status;

  useEffect(() => {
    if (!phase || phase === lastPhase.current) return;
    const before = lastPhase.current;
    lastPhase.current = phase;
    if (phase === "analysing" && before === "transcribing") announce("Transcription finished. Analysing the transcript.", { visible: false });
    if (phase === "completed" && before) {
      announce("Results are ready", { visible: false });
      setReveal(true);
    }
    if (phase === "failed" && before) announce("This meeting could not be processed", { visible: false });
  }, [phase, announce]);

  const suffix = phase === "transcribing" || phase === "analysing" ? " (processing)" : phase === "failed" ? " (failed)" : "";
  const title = lost ? `Meeting not found | ${BASE}` : detail ? `${reveal && phase === "completed" ? "Ready: " : ""}${name}${suffix} | ${BASE}` : null;
  useEffect(() => {
    if (title) document.title = title;
  }, [title]);

  // Move focus to the heading once the first answer is in, if nothing took it.
  useEffect(() => {
    if (focused.current || !m.loaded) return;
    focused.current = true;
    const a = document.activeElement;
    if (!a || a === document.body || a.id === "main") document.querySelector<HTMLElement>("#main h1")?.focus();
  }, [m.loaded]);

  if (lost) return <MeetingGone />;
  if (!detail) {
    if (m.fatal || m.failures >= 1) return <MeetingTrouble fatal={m.fatal} serverError={m.serverError} onRetry={m.reload} />;
    return <MeetingLoading />;
  }

  const segs = orderedSegments(detail.segments, null);
  const header = (
    <MeetingHeader
      name={name}
      status={detail.status}
      createdAt={m.createdAt}
      language={detail.language}
      lines={segs.length}
      duration={segs.length ? segs[segs.length - 1].end : null}
      onDelete={detail.status === "completed" ? () => setDeleting(true) : undefined}
    />
  );
  const serverMessage = m.serverError ? `The server reported a problem: ${sentence(m.serverError.message)}` : null;
  const retried = () => {
    // A draft written from the earlier results no longer matches the new ones
    forgetDraft(id);
    setRestartedAt(new Date().toISOString());
    m.mutate((d) => ({ ...d, status: "processing", error: null, text: null, segments: [] }));
    m.reload();
  };

  return (
    <div className={WRAP}>
      {m.fatal && (
        <div role="alert" className="mb-4 rounded-[4px] border border-mark-unsaid-line bg-mark-unsaid p-4">
          <p className="font-semibold text-mark-unsaid-ink">Could not refresh this meeting.</p>
          <p className="mt-0.5 text-[0.9375rem]">{sentence(m.fatal.message)}</p>
          <p className="mt-0.5 text-[0.9375rem] text-ink-soft">What is on screen is from a moment ago.</p>
          <Button variant="primary" className="mt-3 !min-h-11" onClick={m.reload}>
            Try again
          </Button>
        </div>
      )}
      {detail.status === "failed" && header}
      {detail.status === "processing" && (
        <ProcessingView
          detail={detail}
          createdAt={restartedAt ?? m.createdAt}
          reconnecting={m.failures >= 2}
          serverMessage={serverMessage}
          header={header}
        />
      )}
      {detail.status === "failed" && <FailedView id={id} detail={detail} onDelete={() => setDeleting(true)} onRetried={retried} />}
      {detail.status === "completed" && <Desk id={id} detail={detail} reveal={reveal} header={header} onRetried={retried} />}
      {m.failures >= 2 && detail.status !== "processing" && (
        <p role="status" className="mt-4 text-[0.9375rem] text-ink-soft">
          {serverMessage ? `${serverMessage} We keep trying.` : "Reconnecting."}
        </p>
      )}
      <DeleteDialog
        target={deleting ? { id, name: m.filename ?? "this meeting" } : null}
        onClose={() => setDeleting(false)}
        onDeleted={() => {
          forgetDraft(id);
          setDeleting(false);
          router.push("/app");
        }}
      />
    </div>
  );
}
