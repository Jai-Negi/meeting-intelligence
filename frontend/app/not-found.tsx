import type { Metadata } from "next";

import { Button } from "./_components/ui/button";
import { SiteFooter } from "./_components/site/site-footer";
import { SiteHeader } from "./_components/site/site-header";

export const metadata: Metadata = {
  title: "Page not found",
  robots: { index: false },
};

export default function NotFound() {
  return (
    <>
      <SiteHeader />
      <main id="main" tabIndex={-1} className="on-petrol min-h-[60dvh] bg-petrol text-on-petrol outline-none">
        <div className="mx-auto max-w-[1200px] px-5 pt-14 pb-24 sm:px-8 lg:px-10 lg:pt-20 lg:pb-32">
          <h1 className="max-w-[18ch] text-[clamp(2rem,4.5vw+1rem,4rem)] leading-[1.04] font-[650] tracking-[-0.025em] text-balance">
            This page is <span className="underline decoration-lemon decoration-[6px] underline-offset-[8px]">not here</span>.
          </h1>
          <p className="mt-6 max-w-[34rem] text-[1.1875rem] text-on-petrol-soft">
            The link may be old, or the address may have a typo.
          </p>
          <div className="mt-8 flex flex-col gap-x-6 gap-y-2 sm:flex-row sm:items-center">
            <Button href="/" variant="lemon">
              Go to the home page
            </Button>
            <Button href="/app" variant="quiet" className="!bg-transparent !text-on-petrol !border-on-petrol-soft">
              Open the app
            </Button>
          </div>
        </div>
      </main>
      <SiteFooter />
    </>
  );
}
