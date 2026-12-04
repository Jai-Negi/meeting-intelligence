import Link from "next/link";

import { Button } from "../_components/ui/button";

export function Close() {
  return (
    <section aria-labelledby="close-title" className="on-petrol bg-petrol text-on-petrol">
      <div className="mx-auto max-w-[1200px] px-5 py-14 sm:px-8 lg:px-10 lg:py-16">
        <div className="grid grid-cols-[minmax(0,1fr)] items-end gap-x-12 gap-y-10 lg:grid-cols-12">
          <h2
            id="close-title"
            className="text-[clamp(2.25rem,4vw+1rem,4.5rem)] leading-[1.02] font-[650] tracking-[-0.025em] text-balance lg:col-span-7"
          >
            Try it on one meeting.
          </h2>
          <div className="lg:col-span-5">
            <div className="flex flex-col gap-x-6 gap-y-2 sm:flex-row sm:items-center">
              <Button href="/app" variant="lemon">
                Upload a meeting
              </Button>
              <Link
                href="/app/sample"
                className="inline-flex min-h-12 items-center justify-center text-base font-semibold underline decoration-2 underline-offset-[6px] sm:justify-start"
              >
                Open the sample meeting
              </Link>
            </div>
            <p className="mt-6 text-[1.0625rem] text-on-petrol-soft">
              Free to run yourself. Open source, MIT licence.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
