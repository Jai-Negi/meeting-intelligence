"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

type Announce = (message: string, options?: { visible?: boolean }) => void;

const ToastContext = createContext<Announce>(() => {});

/** Say something to screen readers, and optionally show it for a few seconds. */
export function useAnnounce(): Announce {
  return useContext(ToastContext);
}

/**
 * One polite live region for the whole app, kept out of sight, and a separate
 * small toast for what is worth showing. A quiet announcement never replaces
 * or hides a toast that is on screen.
 */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [live, setLive] = useState("");
  const [shown, setShown] = useState("");
  const [on, setOn] = useState(false);
  const hide = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const clear = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  const announce = useCallback<Announce>((text, options) => {
    // Clear first so the same words twice are still read out.
    setLive("");
    requestAnimationFrame(() => setLive(text));
    if (options?.visible === false) return;
    clearTimeout(hide.current);
    clearTimeout(clear.current);
    setShown(text);
    setOn(true);
    hide.current = setTimeout(() => {
      setOn(false);
      clear.current = setTimeout(() => setShown(""), 250);
    }, 4000);
  }, []);

  useEffect(
    () => () => {
      clearTimeout(hide.current);
      clearTimeout(clear.current);
    },
    [],
  );
  const value = useMemo(() => announce, [announce]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <p role="status" aria-live="polite" className="sr-only">
        {live}
      </p>
      <div className="pointer-events-none fixed inset-x-0 bottom-4 z-50 flex justify-center px-4" aria-hidden="true">
        <p
          className={`a-toast rounded-[4px] bg-primary-deep px-4 py-3 text-[0.9375rem] font-medium text-on-primary ${on && shown ? "is-on" : ""}`}
          hidden={!shown}
        >
          {shown}
        </p>
      </div>
    </ToastContext.Provider>
  );
}
