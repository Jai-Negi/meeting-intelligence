"use client";

import { useSyncExternalStore } from "react";

import { sentence } from "./format";
import { allowedExtensions, formatList, getHealth, isAllowedFile, isOverLimit, refreshHealth } from "./health";
import type { UploadResult } from "./types";
import { UploadCancelled, UploadError, uploadMeeting, type UploadHandle } from "./upload";

export type UploadState =
  | { phase: "idle" }
  | { phase: "uploading"; file: File; loaded: number; total: number }
  | { phase: "error"; file: File; message: string; retry: boolean; formats: boolean; unsure: boolean }
  | { phase: "done"; file: File; result: UploadResult };

// The upload lives here, outside any page, so moving around the app does not
// cancel it. The shell watches this and tells the person when it finishes.
let state: UploadState = { phase: "idle" };
let handle: UploadHandle | null = null;
// Each start gets a number. Cancelling moves the count on, so a start that is
// still waiting on /health sees it was cancelled and stops.
let attempt = 0;
const listeners = new Set<() => void>();
const IDLE: UploadState = { phase: "idle" };

function set(next: UploadState) {
  state = next;
  listeners.forEach((l) => l());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useUploadState(): UploadState {
  return useSyncExternalStore(subscribe, () => state, () => IDLE);
}

/** Whether a refused upload was refused for its type, so the accepted formats are worth showing. Size and name refusals are 400s too. */
export function isFormatRefusal(status: number, message: string): boolean {
  return status === 415 || (status === 400 && /unsupported file type/i.test(message));
}

function fail(file: File, message: string, extra: { retry?: boolean; formats?: boolean; unsure?: boolean } = {}) {
  set({ phase: "error", file, message, retry: extra.retry ?? false, formats: extra.formats ?? false, unsure: extra.unsure ?? false });
}

/** Checks the file, then uploads with real progress. A second call while busy is ignored. */
export async function startUpload(file: File): Promise<void> {
  if (state.phase === "uploading") return;
  const mine = ++attempt;
  set({ phase: "uploading", file, loaded: 0, total: file.size });
  const health = await getHealth();
  if (mine !== attempt) return;
  const provider = health?.transcription_provider ?? null;
  if (!isAllowedFile(file.name, provider)) {
    return fail(file, `This file type is not accepted. Use ${formatList(allowedExtensions(provider))}.`);
  }
  if (file.size === 0) return fail(file, "That file is empty.");
  if (isOverLimit(file.size, health?.max_upload_mb ?? null)) {
    // The limit kept from page load may be out of date, so ask again before refusing.
    // If the server cannot be reached, the upload goes ahead and the server decides.
    const fresh = await refreshHealth();
    if (mine !== attempt) return;
    const maxUploadMb = fresh?.max_upload_mb ?? null;
    if (isOverLimit(file.size, maxUploadMb)) {
      return fail(file, `This recording is larger than the ${maxUploadMb} MB limit.`);
    }
  }
  const up = uploadMeeting(file, (loaded, total) => {
    if (mine === attempt && state.phase === "uploading") set({ phase: "uploading", file, loaded, total });
  });
  handle = up;
  try {
    const result = await up.done;
    if (mine === attempt) set({ phase: "done", file, result });
  } catch (err) {
    if (mine !== attempt || err instanceof UploadCancelled) return;
    if (err instanceof UploadError && err.failure.kind === "server") {
      const { status, message } = err.failure;
      fail(file, sentence(message), {
        formats: isFormatRefusal(status, message),
        retry: status >= 500 || status === 408 || status === 429,
      });
    } else if (err instanceof UploadError && err.failure.kind === "unsure") {
      fail(file, "The upload may have worked. Check your meetings before trying again.", { retry: true, unsure: true });
      // Ask the library (if it is on screen) to look again, so a saved upload shows up.
      window.dispatchEvent(new Event("library:reload"));
    } else if (err instanceof UploadError && err.failure.kind === "stalled") {
      fail(file, `${err.failure.message} Check your connection, then try again.`, { retry: true });
    } else {
      fail(file, "Could not reach the server. Check your connection, then try again.", { retry: true });
    }
  } finally {
    if (handle === up) handle = null;
  }
}

export function cancelUpload() {
  attempt += 1;
  handle?.abort();
  handle = null;
  if (state.phase === "uploading") set(IDLE);
}

export function resetUpload() {
  if (state.phase !== "uploading") set(IDLE);
}
