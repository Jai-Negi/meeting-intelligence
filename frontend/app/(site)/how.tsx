import type { ReactNode } from "react";

import { MarkIcon, Marker } from "../_components/ui/marker";

const SAMPLE = "text-[0.8125rem] text-ink-soft";

function Step({
  n,
  title,
  text,
  children,
}: {
  n: number;
  title: string;
  text: string;
  children: ReactNode;
}) {
  return (
    <li className="grid grid-cols-[minmax(0,1fr)] gap-x-12 gap-y-4 border-t border-line py-7 first:border-t-2 first:border-ink lg:grid-cols-12">
      <div className="grid grid-cols-[2.75rem_minmax(0,1fr)] gap-x-3 lg:col-span-5">
        <span aria-hidden="true" className="text-[2.75rem] leading-[0.95] font-[650] tracking-[-0.04em] text-petrol">
          {n}
        </span>
        <div>
          <h3 className="text-[1.25rem] leading-tight font-bold tracking-[-0.01em]">
            {title}
          </h3>
          <p className="mt-1.5 max-w-[44ch] text-[0.9375rem] text-ink-soft">{text}</p>
        </div>
      </div>
      <div className="min-w-0 lg:col-span-7">{children}</div>
    </li>
  );
}

export function How() {
  return (
    <section id="how" aria-labelledby="how-title" className="border-y border-line bg-surface">
      <div className="mx-auto max-w-[1200px] px-5 py-16 sm:px-8 lg:px-10 lg:py-20">
        <h2
          id="how-title"
          className="text-[clamp(1.75rem,2vw+1rem,2.5rem)] leading-[1.08] font-[650] tracking-[-0.02em] text-balance"
        >
          How it works, in four steps
        </h2>

        <ol className="mt-8">
          <Step
            n={1}
            title="Upload"
            text="mp3, m4a, wav, mp4, webm, ogg or flac. Up to 25MB when the operator uses Groq transcription; the limit is set by whoever runs it otherwise."
          >
            <div className="rounded-[4px] border border-line bg-ground p-4">
              <p className="[overflow-wrap:anywhere] text-[0.9375rem] font-semibold">weekly-sync.m4a</p>
              <div className="mt-2 h-2 w-full bg-line" role="img" aria-label="Upload 42 percent">
                <div className="h-full w-[42%] bg-petrol" />
              </div>
              <p className="mt-2 text-[0.9375rem]">Uploading 42 percent, 8.4 of 20 MB</p>
              <p className={`${SAMPLE} mt-1`}>Sample. aac is accepted only when transcription runs on the server itself.</p>
            </div>
          </Step>

          <Step
            n={2}
            title="Transcribe"
            text="Whisper turns the audio into a transcript with a time for every line. Everything else is checked against it."
          >
            <div className="said space-y-1 rounded-[4px] border border-line bg-ground p-4 text-[1.0625rem] leading-[1.6]">
              {[
                ["0:00", "Okay, let's get going."],
                ["0:04", "First up is the budget."],
                ["0:09", "Sam, where are we on the venue?"],
              ].map(([t, line]) => (
                <p key={t} className="grid grid-cols-[2.75rem_minmax(0,1fr)] gap-x-2">
                  <span className="clock font-wrote pt-[0.35em] text-[0.8125rem] font-medium text-ink-faint">{t}</span>
                  <span>{line}</span>
                </p>
              ))}
              <p className={`${SAMPLE} font-wrote !mt-2`}>Sample. Whisper runs on the server, or on Groq.</p>
            </div>
          </Step>

          <Step
            n={3}
            title="Four agents analyse in parallel"
            text="They read the same transcript at the same time and arrive together. If one fails, you still get the other three and a note."
          >
            <div className="rounded-[4px] border border-line bg-ground p-4">
              <p className="text-[0.9375rem] font-semibold">Analysing the transcript</p>
              <ul className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-[0.9375rem] sm:grid-cols-4">
                {["Action items", "Decisions", "Timeline", "Summary"].map((n) => (
                  <li key={n} className="flex flex-col border-t border-ink pt-1.5">
                    <span className="font-semibold">{n}</span>
                  </li>
                ))}
              </ul>
            </div>
          </Step>

          <Step
            n={4}
            title="Check and send"
            text="Anything in the results that never comes up in the transcript gets a flag. The email is written only when you ask, and it costs tokens."
          >
            <div className="rounded-[4px] border border-line bg-ground p-4">
              <p className="flex items-center gap-1.5 text-[0.8125rem] font-semibold text-ink-soft">
                <MarkIcon kind="action" />
                Action
              </p>
              <p className="text-[1.0625rem] leading-[1.7] font-medium">
                <Marker kind="action" bare>Book the venue walkthrough</Marker>
              </p>
              <p className="text-[0.9375rem] text-ink-soft">
                <Marker kind="unsaid" bare>Owner: Marcus</Marker>. Due: End of the month
              </p>
              <p className="mt-2 flex items-center gap-1.5 text-[0.9375rem] font-semibold text-coral-ink">
                <MarkIcon kind="unsaid" />
                Not said in the meeting
              </p>
            </div>
          </Step>
        </ol>
      </div>
    </section>
  );
}
