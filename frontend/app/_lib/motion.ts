export function prefersReducedMotion(): boolean {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/**
 * Brings a row into view. Inside a scrolling pane only the pane moves, so the
 * page does not jump; otherwise the page scrolls. Instant under reduced motion.
 */
export function scrollRowIntoView(pane: HTMLElement | null, row: HTMLElement | null) {
  if (!row) return;
  const behavior: ScrollBehavior = prefersReducedMotion() ? "auto" : "smooth";
  const scrolls = pane && getComputedStyle(pane).overflowY !== "visible" && pane.scrollHeight > pane.clientHeight + 1;
  if (pane && scrolls) {
    const top = pane.scrollTop + (row.getBoundingClientRect().top - pane.getBoundingClientRect().top);
    pane.scrollTo({ top: Math.max(0, top - pane.clientHeight / 3), behavior });
  } else {
    row.scrollIntoView({ block: "center", behavior });
  }
}
