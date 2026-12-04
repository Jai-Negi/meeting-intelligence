"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "./api";

export type PollState<T> = {
  data: T | null;
  /** An answer the server gave that will not get better by waiting (404, 400). */
  fatal: ApiError | null;
  /** Requests in a row that got no usable answer. */
  failures: number;
  /** The server answered with an error (500s) rather than not answering at all. */
  serverError: ApiError | null;
  loaded: boolean;
};

type Options<T> = {
  /** Return true to stop polling (completed, failed, nothing left to wait for). */
  done: (data: T) => boolean;
  /** Pauses between requests in ms. The last one repeats. Resets when the data changes. */
  steps?: number[];
  /** Changes when the data changed in a way that resets the backoff. */
  signature?: (data: T) => string;
  enabled?: boolean;
};

const DEFAULT_STEPS = [2000, 3000, 5000, 8000];

/**
 * Polls without overlapping requests. Waits while the tab is hidden, retries
 * with backoff after a failure, aborts on unmount and never sets state after.
 */
export function usePoll<T>(fetcher: (signal: AbortSignal) => Promise<T>, options: Options<T>) {
  const { enabled = true } = options;
  const [state, setState] = useState<PollState<T>>({ data: null, fatal: null, failures: 0, serverError: null, loaded: false });
  const [epoch, setEpoch] = useState(0);
  const latest = useRef({ fetcher, options });

  useEffect(() => {
    latest.current = { fetcher, options };
  });

  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let ctrl: AbortController | null = null;
    let running = false;
    let waiting = false;
    let calm = 0;
    let fails = 0;
    let lastSig = "";

    const later = (ms: number) => {
      clearTimeout(timer);
      timer = setTimeout(run, ms);
    };

    async function run() {
      if (!alive || running) return;
      if (document.hidden) {
        waiting = true;
        return;
      }
      waiting = false;
      running = true;
      ctrl = new AbortController();
      const { fetcher: get, options: opt } = latest.current;
      const steps = opt.steps ?? DEFAULT_STEPS;
      try {
        const data = await get(ctrl.signal);
        if (!alive) return;
        fails = 0;
        const sig = opt.signature?.(data) ?? "";
        calm = sig === lastSig ? calm + 1 : 0;
        lastSig = sig;
        // Same signature as what is on screen: keep the same object, so nothing re-renders for nothing.
        setState((prev) =>
          prev.data !== null && prev.loaded && !prev.fatal && prev.failures === 0 && !prev.serverError && opt.signature && opt.signature(prev.data) === sig
            ? prev
            : { data, fatal: null, failures: 0, serverError: null, loaded: true },
        );
        running = false;
        if (!opt.done(data)) later(steps[Math.min(calm, steps.length - 1)]);
      } catch (err) {
        if (!alive || (err instanceof DOMException && err.name === "AbortError")) return;
        running = false;
        if (err instanceof ApiError && err.status >= 400 && err.status < 500 && err.status !== 408 && err.status !== 429) {
          setState((s) => ({ ...s, fatal: err, failures: 0, loaded: true }));
          return;
        }
        fails += 1;
        const serverError = err instanceof ApiError ? err : null;
        setState((s) => ({ ...s, failures: fails, serverError }));
        later(steps[Math.min(fails - 1, steps.length - 1)]);
      } finally {
        running = false;
      }
    }

    const onVisible = () => {
      if (!document.hidden && waiting) void run();
    };
    const onOnline = () => {
      if (fails > 0) void run();
    };
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("online", onOnline);
    void run();
    return () => {
      alive = false;
      clearTimeout(timer);
      ctrl?.abort();
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("online", onOnline);
    };
  }, [enabled, epoch]);

  /** Fetch again now and start polling again if it had stopped. */
  const reload = useCallback(() => {
    setState((s) => (s.fatal ? { ...s, fatal: null } : s));
    setEpoch((e) => e + 1);
  }, []);
  /** Change what is on screen without a request, for deletes and retries. */
  const mutate = useCallback((update: (data: T) => T) => {
    setState((s) => (s.data === null ? s : { ...s, data: update(s.data) }));
  }, []);

  return { ...state, reload, mutate };
}
