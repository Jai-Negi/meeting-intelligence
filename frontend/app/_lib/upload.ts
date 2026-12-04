import { API_URL } from "./api";
import { parseUploadResult } from "./parse";
import type { UploadResult } from "./types";

export type UploadFailure =
  | { kind: "network" }
  | { kind: "stalled"; message: string }
  /** Every byte went up, then the answer never came. The recording may well have been saved. */
  | { kind: "unsure" }
  | { kind: "server"; status: number; message: string };

export type UploadHandle = {
  done: Promise<UploadResult>;
  abort: () => void;
};

/** Thrown when the person cancels, so callers can tell it from a failure. */
export class UploadCancelled extends Error {}

export class UploadError extends Error {
  readonly failure: UploadFailure;
  constructor(failure: UploadFailure) {
    super(failure.kind === "server" || failure.kind === "stalled" ? failure.message : failure.kind);
    this.failure = failure;
  }
}

// No limit on the whole upload (recordings are big), only on silence.
const STALL_MS = 60_000;
const REPLY_MS = 120_000;

function detailOf(text: string, fallback: string): string {
  try {
    const body: unknown = JSON.parse(text);
    if (typeof body === "object" && body !== null && "detail" in body && typeof body.detail === "string") {
      return body.detail;
    }
  } catch {
    // not JSON: use the fallback
  }
  return fallback;
}

/** POST /meetings/upload with progress, which fetch cannot report. */
export function uploadMeeting(
  file: File,
  onProgress: (loaded: number, total: number) => void,
): UploadHandle {
  const xhr = new XMLHttpRequest();
  let stalled: string | null = null;
  let sent = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const watch = (ms: number, message: string) => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      stalled = message;
      xhr.abort();
    }, ms);
  };

  const done = new Promise<UploadResult>((resolve, reject) => {
    xhr.open("POST", `${API_URL}/meetings/upload`);
    xhr.upload.onprogress = (e) => {
      watch(STALL_MS, "The upload stopped moving for a minute.");
      if (e.lengthComputable) onProgress(e.loaded, e.total);
    };
    xhr.upload.onload = () => {
      sent = true;
      watch(REPLY_MS, "The server took too long to answer after the upload.");
    };
    xhr.onerror = () => reject(new UploadError(sent ? { kind: "unsure" } : { kind: "network" }));
    xhr.onabort = () =>
      reject(
        stalled
          ? new UploadError(sent ? { kind: "unsure" } : { kind: "stalled", message: stalled })
          : new UploadCancelled(),
      );
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        let body: unknown = null;
        try {
          body = JSON.parse(xhr.responseText);
        } catch {
          // handled below
        }
        const result = parseUploadResult(body);
        if (result) return resolve(result);
        return reject(
          new UploadError({ kind: "server", status: xhr.status, message: "The server sent an answer this page could not read" }),
        );
      }
      reject(
        new UploadError({
          kind: "server",
          status: xhr.status,
          message: detailOf(xhr.responseText, `The server refused the recording (error ${xhr.status})`),
        }),
      );
    };
    const form = new FormData();
    form.append("file", file);
    watch(STALL_MS, "The upload did not start moving.");
    xhr.send(form);
  }).finally(() => clearTimeout(timer));
  return { done, abort: () => xhr.abort() };
}
