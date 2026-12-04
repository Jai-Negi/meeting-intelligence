"use client";

import { useEffect, useState } from "react";

import { parseUtc } from "./time";

/** Seconds since the upload, from its created_at, ticking each second. */
export function useElapsed(createdAt: string | null): number {
  const [now, setNow] = useState(() => Date.now());
  const [fallback] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const parsed = createdAt ? parseUtc(createdAt).getTime() : Number.NaN;
  const start = Number.isNaN(parsed) ? fallback : parsed;
  return Math.max(0, Math.floor((now - start) / 1000));
}
