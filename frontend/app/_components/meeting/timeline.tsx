import { parseClock } from "../../_lib/time";
import type { TimelineEvent } from "../../_lib/types";
import { Section, SectionEmpty } from "./section";

type Props = {
  events: TimelineEvent[];
  failedReason: string | undefined;
  unreadable?: number;
  /** Jump to the transcript line at this many seconds. Null when there are no timed lines. */
  onJump: ((seconds: number) => void) | null;
};

export function Timeline({ events, failedReason, unreadable, onJump }: Props) {
  return (
    <Section id="timeline" title="Timeline" count={events.length}>
      {events.length === 0 && (
        <SectionEmpty what="timeline" failedReason={failedReason} unreadable={unreadable} none="No timeline events were found in this meeting." />
      )}
      <ol className="a-timeline">
        {events.map((e, i) => {
          const seconds = parseClock(e.approx_time);
          return (
            <li key={i} className="a-tl">
              <div className="a-tl-time clock">
                {e.approx_time && seconds !== null && onJump ? (
                  <button
                    type="button"
                    onClick={() => onJump(seconds)}
                    aria-label={`Go to ${e.approx_time} in the transcript`}
                    className="a-link press min-h-11 text-left font-semibold underline underline-offset-4"
                  >
                    {e.approx_time}
                  </button>
                ) : (
                  e.approx_time && <span className="text-ink-soft">{e.approx_time}</span>
                )}
              </div>
              <div className="min-w-0 pb-5 [overflow-wrap:anywhere]">
                <p className="font-semibold">{e.topic}</p>
                <p className="text-ink-soft">{e.summary}</p>
              </div>
            </li>
          );
        })}
      </ol>
    </Section>
  );
}
