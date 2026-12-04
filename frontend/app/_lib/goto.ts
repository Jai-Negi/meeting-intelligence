import { prefersReducedMotion } from "./motion";

/** Scrolls to a part of the page and moves keyboard focus there, so a link does not drop focus on the page. */
export function goTo(id: string) {
  const el = document.getElementById(id);
  if (!el) return;
  el.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "start" });
  el.focus({ preventScroll: true });
  history.replaceState(null, "", `#${id}`);
}
