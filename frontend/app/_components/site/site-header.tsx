import Link from "next/link";

import { Button } from "../ui/button";
import { Wordmark } from "./wordmark";

const LINKS = [
  { href: "/#how", label: "How it works" },
  { href: "/#numbers", label: "Numbers" },
  { href: "/app/sample", label: "Sample" },
];

/** Petrol, so it reads as one block with the hero below it. */
export function SiteHeader() {
  return (
    <header className="on-petrol bg-petrol text-on-petrol">
      <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-x-8 gap-y-1 px-5 pt-3 pb-1 sm:px-8 sm:py-4 lg:px-10">
        <Wordmark />
        <nav aria-label="Main" className="order-3 flex w-full flex-wrap gap-x-1 gap-y-0 sm:order-none sm:w-auto sm:gap-x-2">
          {LINKS.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              className="inline-flex min-h-11 items-center px-3 text-[0.9375rem] font-medium text-on-petrol-soft underline-offset-4 hover:text-on-petrol hover:underline"
            >
              {l.label}
            </Link>
          ))}
        </nav>
        <div className="hidden sm:block">
          <Button href="/app" variant="lemon" className="!min-h-11">
            Upload a meeting
          </Button>
        </div>
      </div>
    </header>
  );
}
