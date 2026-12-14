import { API_URL } from "./api";
import type { Health, TranscriptionProvider } from "./types";

export const ALL_EXTENSIONS = [".mp3", ".m4a", ".wav", ".mp4", ".webm", ".ogg", ".flac", ".aac"] as const;

/** Groq's hosted Whisper does not take aac, so it is refused up front. */
export function allowedExtensions(provider: TranscriptionProvider | null): string[] {
  return provider === "groq" ? ALL_EXTENSIONS.filter((e) => e !== ".aac") : [...ALL_EXTENSIONS];
}

export function isAllowedFile(name: string, provider: TranscriptionProvider | null): boolean {
  const dot = name.lastIndexOf(".");
  if (dot < 0) return false;
  return allowedExtensions(provider).includes(name.slice(dot).toLowerCase());
}

/** "mp3, m4a, wav and flac" style list for messages. */
export function formatList(extensions: string[]): string {
  const names = extensions.map((e) => e.replace(".", ""));
  if (names.length < 2) return names.join("");
  return `${names.slice(0, -1).join(", ")} or ${names[names.length - 1]}`;
}

const BYTES_PER_MB = 1024 * 1024;

/** The limit text for the upload panel, from the limit /health reports. Null when unknown. */
export function limitText(maxUploadMb: number | null): string | null {
  return maxUploadMb === null ? null : `Up to ${maxUploadMb} MB per recording.`;
}

/**
 * True when the file is over the server's limit, counted the way the server
 * counts it (1 MB is 1024 x 1024 bytes). Unknown limit: never blocks, and the
 * server still decides.
 */
export function isOverLimit(sizeBytes: number, maxUploadMb: number | null): boolean {
  return maxUploadMb !== null && sizeBytes > maxUploadMb * BYTES_PER_MB;
}

export function providerNote(provider: TranscriptionProvider | null): string | null {
  if (provider === "groq") return "Transcribed by: Groq";
  if (provider === "local") return "Transcribed on the server";
  return null;
}

async function fetchHealth(signal?: AbortSignal): Promise<Health | null> {
  try {
    const res = await fetch(`${API_URL}/health`, { signal: signal ?? AbortSignal.timeout(4000) });
    if (!res.ok) return null;
    const body: unknown = await res.json();
    if (typeof body !== "object" || body === null) return null;
    const provider = "transcription_provider" in body ? body.transcription_provider : null;
    const maxUploadMb = "max_upload_mb" in body ? body.max_upload_mb : null;
    return {
      status: "ok",
      transcription_provider: provider === "groq" || provider === "local" ? provider : null,
      max_upload_mb: typeof maxUploadMb === "number" && Number.isInteger(maxUploadMb) && maxUploadMb > 0 ? maxUploadMb : null,
    };
  } catch {
    return null;
  }
}

let cached: Promise<Health | null> | null = null;

/**
 * Null when /health fails: callers then use the full list and show no limit.
 * One shared request, and a failure is not remembered so a later call retries.
 */
export function getHealth(): Promise<Health | null> {
  if (!cached) {
    cached = fetchHealth().then((h) => {
      if (h === null) cached = null;
      return h;
    });
  }
  return cached;
}

/** Asks the server again, ignoring the answer kept from earlier. */
export function refreshHealth(): Promise<Health | null> {
  cached = null;
  return getHealth();
}
