"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, type ReactNode } from "react";

import { providerNote } from "../../_lib/health";
import { useHealth } from "../../_lib/use-health";
import { Wordmark } from "../site/wordmark";
import { ToastProvider } from "../ui/toast";
import { UploadWatcher } from "./upload-watcher";

const NAV = [
  { href: "/app", label: "Meetings", match: (p: string) => p === "/app" || p.startsWith("/app/meetings") },
  { href: "/app/sample", label: "Sample", match: (p: string) => p.startsWith("/app/sample") },
];

/** A petrol bar like the landing's, then the page. Focus moves to the heading on route change. */
export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const first = useRef(true);
  const { health } = useHealth();
  const note = health ? providerNote(health.transcription_provider) : null;

  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    const heading = document.querySelector<HTMLElement>("#main h1");
    (heading ?? document.getElementById("main"))?.focus();
  }, [pathname]);

  return (
    <ToastProvider>
      <header className="on-petrol bg-petrol text-on-petrol">
        <div className="mx-auto flex min-h-14 max-w-[1360px] flex-wrap items-center gap-x-5 px-4 sm:px-6">
          <Wordmark tone="petrol" />
          <nav aria-label="App" className="flex gap-1">
            {NAV.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                aria-current={item.match(pathname) ? "page" : undefined}
                className="a-nav inline-flex min-h-14 items-center px-2.5 text-[0.9375rem] font-medium text-on-petrol-soft"
              >
                {item.label}
              </Link>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-4">
            {note && <p className="hidden text-[0.8125rem] text-on-petrol-soft md:block">{note}</p>}
            <UploadWatcher />
            {pathname !== "/app" && (
              <Link
                href="/app#upload"
                className="press inline-flex min-h-11 items-center rounded-[4px] bg-lemon px-4 text-[0.9375rem] font-semibold text-ink active:scale-[0.97]"
              >
                Upload a meeting
              </Link>
            )}
          </div>
        </div>
      </header>
      <main id="main" tabIndex={-1} className="outline-none">
        {children}
      </main>
    </ToastProvider>
  );
}
