"use client";

import { useEffect } from "react";

// The same condition as the pinned layout in story-pinned.css (scripting is on if this code runs).
const QUERY = "(min-width: 56.25rem) and (min-height: 45rem) and (prefers-reduced-motion: no-preference)";

/**
 * Loads the scroll driver only where the story can be pinned. Renders nothing and holds no state.
 * The pinned layout applies only while the section carries data-pinned, which this sets just before
 * the driver starts. If this script never loads, or anything here fails, the attribute is never set
 * or is taken off, and the readable static sequence shows instead of six screens of the first frame.
 */
export function StoryDriver() {
  useEffect(() => {
    const mq = window.matchMedia(QUERY);
    let stop: (() => void) | null = null;
    let gen = 0;
    let failed = false;

    const unpin = () => {
      stop?.();
      stop = null;
      document.getElementById("how")?.removeAttribute("data-pinned");
    };

    const fallBack = (cause: unknown) => {
      console.error("Scroll story: showing the static sequence.", cause);
      failed = true;
      unpin();
    };

    const sync = async () => {
      const id = ++gen;
      unpin();
      if (failed || !mq.matches) return;
      try {
        // Text scaled up with the root font size (not the browser setting) does not change the query.
        if (parseFloat(getComputedStyle(document.documentElement).fontSize) > 20) {
          fallBack("the text size is larger than the pinned layout is drawn for");
          return;
        }
        const mod = await import("../../_lib/scroll-driver");
        if (id !== gen || !mq.matches) return;
        const section = document.getElementById("how");
        const track = section?.querySelector<HTMLElement>("[data-story-track]");
        const stage = section?.querySelector<HTMLElement>("[data-story-stage]");
        const camera = section?.querySelector<HTMLElement>("[data-story-cam]");
        if (!section || !track || !stage || !camera) throw new Error("the story markup is missing a track, stage or camera");
        // Pinned first, so the driver measures the pinned layout it is about to drive
        section.setAttribute("data-pinned", "");
        stop = mod.startScrollDriver({ track, stage, camera, scenes: 6, onFail: fallBack });
      } catch (cause) {
        fallBack(cause);
      }
    };

    mq.addEventListener("change", sync);
    void sync();
    return () => {
      gen++;
      mq.removeEventListener("change", sync);
      unpin();
    };
  }, []);
  return null;
}
