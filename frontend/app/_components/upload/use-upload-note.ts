"use client";

import { providerNote } from "../../_lib/health";
import { useHealth } from "../../_lib/use-health";

/** The transcription provider and its note, from /health, for the upload panel. */
export function useUploadHealthNote() {
  const { health, retry } = useHealth();
  const provider = health?.transcription_provider ?? null;
  return { provider, note: health ? providerNote(provider) : null, unreachable: health === null, retry };
}
