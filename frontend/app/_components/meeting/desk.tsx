"use client";

import { useCallback, useMemo, useState, type ReactNode } from "react";

import { draftEmail } from "../../_lib/api";
import { groupFlags } from "../../_lib/flags";
import { emailGapNote, parseFailedSteps } from "../../_lib/partial";
import { hasTimes, orderedSegments, segmentAt } from "../../_lib/segments";
import { SAMPLE_EMAIL, SAMPLE_NOTE } from "../../_lib/fixtures/sample-meeting";
import type { EmailDraft, MeetingDetail } from "../../_lib/types";
import { EmailEditor } from "../email/email-editor";
import { ActionItems } from "./action-items";
import { ChecksPanel } from "./checks-panel";
import { Decisions } from "./decisions";
import { PartialNotice } from "./partial-notice";
import { Section } from "./section";
import { SectionNav } from "./section-nav";
import { Summary } from "./summary";
import { Timeline } from "./timeline";
import { Transcript } from "./transcript";
import { useSource } from "./use-source";

type Props = { id: string; detail: MeetingDetail; sample?: boolean; reveal: boolean; header: ReactNode; onRetried?: () => void };

/** Focus something once the view has switched and it is on screen. */
function focusSoon(selector: string) {
  requestAnimationFrame(() => document.querySelector<HTMLElement>(selector)?.focus());
}

const sampleDraft = async (): Promise<EmailDraft> => SAMPLE_EMAIL;

/** The desk: results on the left, the transcript on the right. One column on a phone. */
export function Desk({ id, detail, sample, reveal, header, onRetried }: Props) {
  const segments = useMemo(() => orderedSegments(detail.segments, detail.text), [detail.segments, detail.text]);
  const source = useSource(segments);
  const [view, setView] = useState<"results" | "transcript">("results");
  const [owner, setOwner] = useState("");
  const [back, setBack] = useState<string | null>(null);
  const groups = useMemo(
    () => groupFlags(detail.flags, { actionItems: detail.action_items, decisions: detail.decisions }),
    [detail],
  );
  const failed = useMemo(() => parseFailedSteps(detail.error), [detail.error]);
  const fetchDraft = useCallback((signal: AbortSignal) => draftEmail(id, signal), [id]);

  const openTranscript = (kind: "action" | "decision", index: number) => {
    setBack(`${kind}-${index}`);
    setView("transcript");
    source.bump();
    focusSoon("[data-transcript-heading]");
  };
  const backToResults = () => {
    setView("results");
    const target = back;
    setBack(null);
    requestAnimationFrame(() => {
      const button = target ? document.querySelector<HTMLElement>(`[data-source-button="${target}"]`) : document.querySelector<HTMLElement>("[data-transcript-chip]");
      button?.focus();
    });
  };
  const timed = hasTimes(segments);

  return (
    <div className="a-desk" data-view={view}>
      <div className="a-results">
        {header}
        {(detail.error || (detail.unreadable ?? 0) > 0) && (
          <PartialNotice
            failed={failed}
            raw={detail.error}
            unreadable={detail.unreadable}
            retry={!sample && onRetried ? { id, onRetried } : undefined}
          />
        )}
        <ChecksPanel
          groups={groups}
          total={detail.flags.length}
          items={detail.action_items}
          decisions={detail.decisions}
          failed={failed}
          onFollow={() => setOwner("")}
        />
        <SectionNav
          items={[
            { id: "summary", label: "Summary" },
            { id: "actions", label: "Actions", count: failed.has("action items") ? null : detail.action_items.length },
            { id: "decisions", label: "Decisions", count: failed.has("decisions") ? null : detail.decisions.length },
            { id: "timeline", label: "Timeline", count: failed.has("timeline") ? null : detail.timeline.length },
            { id: "email", label: "Email" },
          ]}
          onTranscript={() => {
            setBack(null);
            setView("transcript");
            focusSoon("[data-transcript-heading]");
          }}
        />
        <Summary summary={detail.summary} flags={groups.summary} failedReason={failed.get("summary")} unreadable={detail.unreadableBy?.summary} />
        <ActionItems
          items={detail.action_items}
          decisions={detail.decisions}
          flags={groups.actionItems}
          decisionFlags={groups.decisions}
          failedReason={failed.get("action items")}
          unreadable={detail.unreadableBy?.action_items}
          segments={segments}
          owner={owner}
          onOwner={setOwner}
          viewFor={source.viewFor}
          onSource={(i, text) => source.toggle("action", i, text)}
          onOpenTranscript={(i) => openTranscript("action", i)}
          reveal={reveal}
        />
        <Decisions
          decisions={detail.decisions}
          flags={groups.decisions}
          failedReason={failed.get("decisions")}
          unreadable={detail.unreadableBy?.decisions}
          segments={segments}
          viewFor={source.viewFor}
          onSource={(i, text) => source.toggle("decision", i, text)}
          onOpenTranscript={(i) => openTranscript("decision", i)}
          reveal={reveal}
          offset={detail.action_items.length}
        />
        <Timeline
          events={detail.timeline}
          failedReason={failed.get("timeline")}
          unreadable={detail.unreadableBy?.timeline}
          onJump={timed ? (s) => source.jumpTo(segmentAt(segments, s)) : null}
        />
        <Section id="email" title="Follow-up email">
          <EmailEditor
            meetingId={sample ? undefined : id}
            fetchDraft={sample ? sampleDraft : fetchDraft}
            initial={sample ? SAMPLE_EMAIL : undefined}
            banner={sample ? SAMPLE_NOTE : undefined}
            disabledReason={sample ? "Regenerate is not available in the sample." : undefined}
            gap={emailGapNote(failed)}
          />
        </Section>
      </div>
      <div className="a-side">
        <div className="a-back lg:hidden">
          <button type="button" onClick={backToResults} className="a-chip">
            {back ? "Back to the item" : "Back to results"}
          </button>
        </div>
        <Transcript segments={segments} language={detail.language} highlight={source.highlight} scrollTick={source.tick} />
      </div>
    </div>
  );
}
