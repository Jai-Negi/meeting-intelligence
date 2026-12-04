"use client";

import { SAMPLE_MEETING, SAMPLE_NAME, SAMPLE_NOTE } from "../../_lib/fixtures/sample-meeting";
import { orderedSegments } from "../../_lib/segments";
import { Desk } from "./desk";
import { LiveView } from "./live-view";
import { MeetingHeader } from "./meeting-header";
import { WRAP } from "./meeting-notice";

/** One meeting, from first fetch to results. The sample is the same view with a fixture. */
export function MeetingView({ id, sample }: { id: string; sample?: boolean }) {
  if (sample) return <SampleView />;
  return <LiveView key={id} id={id} />;
}

function SampleView() {
  const segs = orderedSegments(SAMPLE_MEETING.segments, null);
  const last = segs[segs.length - 1];
  const header = (
    <>
      <MeetingHeader
        name={SAMPLE_NAME}
        status="completed"
        createdAt={null}
        language={SAMPLE_MEETING.language}
        lines={segs.length}
        duration={last?.end ?? null}
      />
      <p className="mb-5 rounded-[4px] border border-line bg-sunk p-3 text-[0.9375rem] font-medium">{SAMPLE_NOTE}</p>
    </>
  );
  return (
    <div className={WRAP}>
      <Desk id="sample" detail={SAMPLE_MEETING} sample reveal={false} header={header} />
    </div>
  );
}
