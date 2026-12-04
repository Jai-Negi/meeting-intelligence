"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef } from "react";

import { truncateMiddle } from "../../_lib/format";
import { resetUpload, useUploadState } from "../../_lib/upload-store";
import { useAnnounce } from "../ui/toast";

const LINK = "inline-flex min-h-11 items-center text-[0.875rem] font-medium text-lemon underline underline-offset-4";

/**
 * Sits in the shell for the life of the app. Warns before the tab closes
 * mid-upload, sends the person to the meeting when they are still on the
 * upload page, and otherwise keeps a link in the header until it is used.
 */
export function UploadWatcher() {
  const state = useUploadState();
  const pathname = usePathname();
  const router = useRouter();
  const announce = useAnnounce();
  const handled = useRef<string | null>(null);
  const uploading = state.phase === "uploading";

  useEffect(() => {
    if (!uploading) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [uploading]);

  useEffect(() => {
    if (state.phase !== "done") return;
    const id = state.result.job_id;
    if (handled.current !== id) {
      handled.current = id;
      if (pathname === "/app") {
        router.push(`/app/meetings/${encodeURIComponent(id)}`);
        resetUpload();
      } else {
        announce(`${truncateMiddle(state.file.name, 36)} is uploaded.`);
      }
    } else if (pathname === "/app") {
      // Back on the library: the new meeting is in the list, so the reminder is not needed.
      resetUpload();
    }
  }, [state, pathname, router, announce]);

  useEffect(() => {
    if (state.phase === "uploading") announce(`Uploading ${state.file.name}`, { visible: false });
    // Only when an upload starts, not on every progress event.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.phase]);

  if (state.phase === "uploading" && pathname !== "/app") {
    const percent = state.total > 0 ? Math.round((state.loaded / state.total) * 100) : 0;
    return (
      <Link href="/app#upload" className={LINK}>
        Uploading {truncateMiddle(state.file.name, 20)}, {percent} percent
      </Link>
    );
  }
  if (state.phase === "error" && pathname !== "/app") {
    return (
      <Link href="/app#upload" className={LINK}>
        Upload failed. See why
      </Link>
    );
  }
  if (state.phase === "done" && pathname !== "/app") {
    return (
      <span className="flex items-center gap-1">
        <Link
          href={`/app/meetings/${encodeURIComponent(state.result.job_id)}`}
          onClick={() => resetUpload()}
          className={LINK}
        >
          {truncateMiddle(state.file.name, 20)} is uploaded. Open it
        </Link>
        <button
          type="button"
          onClick={() => resetUpload()}
          aria-label="Dismiss the upload notice"
          className="press inline-flex size-11 items-center justify-center text-on-petrol-soft active:scale-[0.97]"
        >
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true" focusable="false">
            <path d="M3 3 11 11M11 3 3 11" fill="none" stroke="currentColor" strokeWidth="2" />
          </svg>
        </button>
      </span>
    );
  }
  return null;
}
