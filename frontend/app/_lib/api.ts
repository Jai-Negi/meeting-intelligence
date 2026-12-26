import {
  parseEmailDraft,
  parseMeetingDetail,
  parseMeetingList,
} from "./parse";
import type { EmailDraft, MeetingDetail, MeetingList } from "./types";

const DEFAULT_API_URL = "http://localhost:8000";

/** The API address from the setting: blank means unset, and trailing slashes go, so paths never start with "//". */
export function apiBase(value: string | undefined): string {
  const trimmed = (value ?? "").trim().replace(/\/+$/, "");
  return trimmed || DEFAULT_API_URL;
}

export const API_URL = apiBase(process.env.NEXT_PUBLIC_API_URL);

/** An error response from the backend, with its plain explanation. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/**
 * Pulls the plain explanation out of an error response from the backend,
 * which sends it as { "detail": "..." }. Falls back to the given message
 * when the response has no readable explanation.
 */
export async function readError(res: Response, fallback: string): Promise<string> {
  try {
    const body: unknown = await res.json();
    if (body && typeof body === "object" && "detail" in body) {
      const detail = (body as { detail: unknown }).detail;
      if (typeof detail === "string") return detail;
    }
  } catch {
    // the response was not JSON, use the fallback below
  }
  return fallback;
}

async function request<T>(
  path: string,
  init: RequestInit | undefined,
  fallback: string,
  parse: (body: unknown) => T | null,
): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, init);
  if (!res.ok) throw new ApiError(res.status, await readError(res, fallback));
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    // handled below: an unreadable body is a bad answer
  }
  const parsed = parse(body);
  if (parsed === null) throw new ApiError(res.status, "The server sent an answer this page could not read.");
  return parsed;
}

async function send(path: string, init: RequestInit, fallback: string): Promise<void> {
  const res = await fetch(`${API_URL}${path}`, init);
  if (!res.ok) throw new ApiError(res.status, await readError(res, fallback));
}

/** True when the request never got an answer (offline, server down, CORS). */
export function isNetworkError(err: unknown): boolean {
  return !(err instanceof ApiError) && !(err instanceof DOMException && err.name === "AbortError");
}

export function listMeetingPage(signal?: AbortSignal, limit = 200) {
  return request<MeetingList>(`/meetings?limit=${limit}`, { signal }, "Could not load your meetings.", parseMeetingList);
}

export function getMeeting(id: string, signal?: AbortSignal) {
  return request<MeetingDetail>(
    `/meetings/${encodeURIComponent(id)}`,
    { signal },
    "Could not load this meeting.",
    parseMeetingDetail,
  );
}

export function retryMeeting(id: string) {
  return send(
    `/meetings/${encodeURIComponent(id)}/retry`,
    { method: "POST" },
    "Could not start this meeting again.",
  );
}

export function deleteMeeting(id: string) {
  return send(`/meetings/${encodeURIComponent(id)}`, { method: "DELETE" }, "Could not delete this meeting.");
}

export function draftEmail(id: string, signal?: AbortSignal) {
  return request<EmailDraft>(
    `/meetings/${encodeURIComponent(id)}/email`,
    { method: "POST", signal },
    "Could not draft the email.",
    parseEmailDraft,
  );
}
