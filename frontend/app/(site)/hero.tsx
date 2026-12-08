import Link from "next/link";

import { Button } from "../_components/ui/button";

/** Short on purpose: the product itself is the story that starts right below. */
export function Hero() {
  return (
    <section aria-labelledby="hero-title" className="bg-ground text-ink">
      <div className="mx-auto grid max-w-[1200px] grid-cols-[minmax(0,1fr)] items-end gap-x-12 gap-y-5 px-5 pt-6 pb-8 sm:px-8 sm:pt-10 sm:pb-10 lg:grid-cols-12 lg:px-10">
        <h1
          id="hero-title"
          className="text-[clamp(2rem,2.6vw+1rem,3.25rem)] leading-[1.06] font-[650] tracking-[-0.025em] text-balance lg:col-span-7"
        >
          From recording to action items you can check.
        </h1>
        <div className="lg:col-span-5">
          <p className="max-w-[40ch] text-[1.0625rem] leading-[1.5] text-ink-soft">
            Upload a meeting. Get actions, decisions and a draft email, with anything unsaid flagged.
          </p>
          <div className="mt-4 flex flex-col gap-x-6 gap-y-1 sm:flex-row sm:items-center">
            <Button href="/app">Upload a meeting</Button>
            <Link
              href="/app/sample"
              className="link-u inline-flex min-h-12 items-center justify-center text-base font-semibold text-ink underline decoration-2 underline-offset-[6px] sm:justify-start"
            >
              Open the sample meeting
            </Link>
          </div>
        </div>
      </div>
    </section>
  );
}
