import Link from "next/link";

import { Wordmark } from "./wordmark";

const REPO = "https://github.com/Jai-Negi/meeting-intelligence";

const LINK =
  "inline-flex min-h-11 items-center text-[0.9375rem] font-medium text-ink-soft underline underline-offset-4 hover:text-ink hover:decoration-2";

export function SiteFooter() {
  return (
    <footer className="border-t border-line bg-ground">
      <div className="mx-auto flex max-w-[1200px] flex-col gap-6 px-5 py-10 sm:px-8 md:flex-row md:items-center md:justify-between lg:px-10">
        <div>
          <Wordmark tone="ground" />
          <p className="mt-1 max-w-[40ch] text-sm text-ink-soft">
            Meeting recordings to action items, decisions and a follow-up email.
          </p>
        </div>
        <nav aria-label="Footer" className="flex flex-wrap gap-x-6">
          <Link href="/app/sample" className={LINK}>
            Sample meeting
          </Link>
          <Link href="/app" className={LINK}>
            Open the app
          </Link>
          <a href={REPO} className={LINK}>
            Source on GitHub
          </a>
          <a href={`${REPO}/blob/main/LICENSE`} className={LINK}>
            MIT licence
          </a>
        </nav>
      </div>
    </footer>
  );
}
