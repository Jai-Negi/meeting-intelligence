import Link from "next/link";

import { Button } from "../_components/ui/button";

export function Close() {
  return (
    <section aria-labelledby="close-title" className="bg-sunk text-ink">
      <div className="mx-auto max-w-[1200px] px-5 py-14 sm:px-8 lg:px-10 lg:py-20">
        <h2
          id="close-title"
          className="text-[clamp(2rem,3vw+1rem,3.5rem)] leading-[1.05] font-[650] tracking-[-0.025em] text-balance"
        >
          Try it on one meeting.
        </h2>
        <div className="mt-6 flex flex-col gap-x-6 gap-y-1 sm:flex-row sm:items-center">
          <Button href="/app">Upload a meeting</Button>
          <Link
            href="/app/sample"
            className="link-u inline-flex min-h-12 items-center justify-center text-base font-semibold underline decoration-2 underline-offset-[6px] sm:justify-start"
          >
            Open the sample meeting
          </Link>
        </div>
        <p className="mt-6 text-[1.0625rem]">Free to run yourself. Open source, MIT licence.</p>
        <p className="mt-1 max-w-[60ch] text-[0.875rem] text-ink-soft">
          Accepts mp3, m4a, wav, mp4, webm, ogg, flac. Up to 25MB with Groq.
        </p>
      </div>
    </section>
  );
}
