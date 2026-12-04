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

/**
 * Only Groq reports a limit (25 MB). With local transcription the server
 * decides and does not say, so there is no limit text and no client block.
 */
export function limitText(provider: TranscriptionProvider | null): string | null {
  return provider === "groq" ? "Up to 25 MB per recording." : null;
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
    return {
      status: "ok",
      transcription_provider: provider === "groq" || provider === "local" ? provider : null,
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
