"use client";

import { providerNote } from "../../_lib/health";
import { useHealth } from "../../_lib/use-health";

/** The transcription provider, its note and the upload limit, from /health, for the upload panel. */
export function useUploadHealthNote() {
  const { health, retry } = useHealth();
  const provider = health?.transcription_provider ?? null;
  const maxUploadMb = health?.max_upload_mb ?? null;
  return { provider, maxUploadMb, note: health ? providerNote(provider) : null, unreachable: health === null, retry };
}
