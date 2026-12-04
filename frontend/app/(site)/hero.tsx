import Link from "next/link";
import type { CSSProperties, ReactNode } from "react";

import { MarkIcon, Marker, MARK_LABEL } from "../_components/ui/marker";
import { Button } from "../_components/ui/button";
import { splitByPhrases } from "../_lib/highlight";
import type { MarkKind } from "../_lib/types";

// The hero moment plays once in about 2.5 seconds, CSS only. Every word is in
// the page from the first byte; the delays only time the sweeps. Each spoken
// line sits level with what the app wrote from it. The Marcus line has no
// connector: the app wrote a name that nobody said.

type Row = {
  time: string;
  said: string;
  phrase?: string;
  kind?: Exclude<MarkKind, "unsaid">;
  sweep?: number;
  connect?: number;
  rise?: number;
  title?: string;
  meta?: string;
};

const ROWS: Row[] = [
  {
    time: "0:33",
    said: "Yes, I'll send the revised budget to Priya by Friday.",
    phrase: "I'll send the revised budget to Priya by Friday",
    kind: "action",
    sweep: 250,
    connect: 770,
    rise: 800,
    title: "Send the revised budget to Priya",
    meta: "Owner: Dana  Due: Friday",
  },
  {
    time: "0:42",
    said: "Good. Then we're going with the vendor quote from Tuesday.",
    phrase: "we're going with the vendor quote from Tuesday",
    kind: "decision",
    sweep: 900,
    connect: 1420,
    rise: 1450,
    title: "Go with the vendor quote from Tuesday",
  },
  { time: "0:55", said: "Someone also needs to book the venue walkthrough, before the end of the month." },
  { time: "1:20", said: "Great. Same time next week, everyone." },
];

const delay = (ms: number) => ({ "--delay": `${ms}ms` }) as CSSProperties;

function Said({ row }: { row: Row }) {
  const parts = splitByPhrases(row.said, row.phrase && row.kind ? [{ text: row.phrase, kind: row.kind }] : []);
  return (
    <p className="said grid grid-cols-[2.75rem_minmax(0,1fr)] gap-x-2 text-[1.0625rem] leading-[1.7]">
      <span className="clock font-wrote pt-[0.4em] text-[0.8125rem] font-medium text-ink-faint">
        {row.time}
      </span>
      <span>
        {parts.map((p, i) =>
          p.kind ? (
            <Marker key={i} kind={p.kind} delay={row.sweep} sweepMs={520} stroke>
              {p.text}
            </Marker>
          ) : (
            p.text
          ),
        )}
      </span>
    </p>
  );
}

function Label({ kind, children }: { kind: MarkKind; children?: ReactNode }) {
  return (
    <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[0.8125rem] font-semibold text-ink-soft">
      <MarkIcon kind={kind} />
      <span className="mr-1.5">{MARK_LABEL[kind]}</span>
      {children && <span className="font-normal whitespace-pre-wrap">{children}</span>}
    </p>
  );
}

export function Hero() {
  return (
    <section aria-labelledby="hero-title" className="on-petrol bg-petrol text-on-petrol">
      <div className="mx-auto max-w-[1200px] px-5 pt-8 pb-12 sm:px-8 lg:px-10 lg:pt-9 lg:pb-12">
        <div className="grid grid-cols-[minmax(0,1fr)] items-end gap-x-12 gap-y-6 lg:grid-cols-12">
          <h1
            id="hero-title"
            className="text-[clamp(2rem,3.2vw+0.9rem,3.75rem)] leading-[1.03] font-[650] tracking-[-0.025em] text-balance lg:col-span-7"
          >
            Turn team meeting recordings into action items, decisions and a follow-up email.
          </h1>
          <div className="lg:col-span-5 lg:pl-6">
            <p className="text-[1.0625rem] leading-[1.5] text-on-petrol-soft">
              Upload a recording. Meeting Intelligence transcribes it and writes up what was agreed,
              then marks anything it could not find in the transcript.
            </p>
            <div className="mt-5 flex flex-col gap-x-5 gap-y-1 sm:flex-row sm:items-center">
              <Button href="/app" variant="lemon">
                Upload a meeting
              </Button>
              <Link
                href="/app/sample"
                className="link-u inline-flex min-h-12 items-center justify-center text-base font-semibold text-on-petrol underline decoration-2 underline-offset-[6px] sm:justify-start"
              >
                Open the sample meeting
              </Link>
            </div>
          </div>
        </div>

        <figure className="mt-8" aria-label="Example: spoken lines and what the app wrote from them">
          <div className="rounded-[4px] bg-surface p-4 text-ink sm:p-6">
            <div className="hidden grid-cols-[minmax(0,1fr)_72px_minmax(0,1fr)] pb-2 text-[0.8125rem] font-semibold text-ink-soft lg:grid">
              <p>What was said</p>
              <span />
              <p>What the app wrote</p>
            </div>
            <div className="divide-y divide-line">
              {ROWS.map((row, i) => (
                <div
                  key={row.time}
                  className="grid grid-cols-[minmax(0,1fr)] gap-y-2 py-3 first:pt-1 last:pb-0 lg:grid-cols-[minmax(0,1fr)_72px_minmax(0,1fr)] lg:gap-y-0"
                >
                  <Said row={row} />
                  <span aria-hidden="true" className="hidden lg:block">
                    {row.connect !== undefined && (
                      <span
                        className="connector mt-[0.9rem] block h-px w-full bg-ink-soft"
                        style={delay(row.connect)}
                      />
                    )}
                  </span>
                  {row.title && row.kind && (
                    <div
                      className="rise pl-[3.25rem] lg:pl-0"
                      style={delay(row.rise ?? 0)}
                    >
                      <p className="text-[1.0625rem] leading-[1.7] font-medium">
                        <Marker kind={row.kind} bare delay={(row.rise ?? 0) + 100}>
                          {row.title}
                        </Marker>
                      </p>
                      <Label kind={row.kind}>{row.meta}</Label>
                    </div>
                  )}
                  {i === 2 && (
                    <div className="rise pl-[3.25rem] lg:col-start-3 lg:pl-0" style={delay(1750)}>
                      <p className="text-[1.0625rem] leading-[1.7] font-medium">
                        <Marker kind="action" bare delay={1850}>
                          Book the venue walkthrough
                        </Marker>
                      </p>
                      <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-[0.8125rem] font-semibold text-ink-soft">
                        <MarkIcon kind="action" />
                        <span className="mr-1.5">Action</span>
                        <span className="font-normal inline-flex flex-wrap gap-x-2">
                          <Marker kind="unsaid" bare delay={1850} sweepMs={520}>
                            Owner: Marcus
                          </Marker>{" "}
                          Due: End of the month
                        </span>
                      </p>
                      <p
                        className="rise mt-2 flex items-start gap-2 rounded-[4px] border border-[#e9b4a8] bg-[#fff1ed] px-3 py-2 text-[0.9375rem] leading-snug"
                        style={delay(2250)}
                      >
                        <MarkIcon kind="unsaid" className="mt-0.5 !text-coral-ink" />
                        <span>
                          <span className="font-semibold text-coral-ink">Not said in the meeting.</span>{" "}
                          Marcus is not named in the meeting
                        </span>
                      </p>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
          <figcaption className="mt-2 text-[0.8125rem] text-on-petrol-soft">
            Example, written by hand. Not from a real meeting. Takes mp3, m4a, wav, mp4, webm, ogg and
            flac; up to 25MB when transcription uses Groq.
          </figcaption>
        </figure>
      </div>
    </section>
  );
}
