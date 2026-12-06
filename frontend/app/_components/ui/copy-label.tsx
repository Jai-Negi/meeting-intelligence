import type { ReactNode } from "react";

/**
 * A button label that swaps to "tick plus Copied" for a moment. Both states sit in the same grid
 * cell, so the width is the wider of the two: nothing shifts and there is no blank space at rest.
 * The copied state is decoration (aria-hidden): the toast already announces the result.
 */
export function CopyLabel({ on, children }: { on: boolean; children: ReactNode }) {
  return (
    <span className="a-copy" data-on={on ? "" : undefined}>
      <span className="a-copy-rest">{children}</span>
      <span className="a-copy-done" aria-hidden="true">
        <svg width="16" height="16" viewBox="0 0 16 16" focusable="false">
          <path d="M3 8.5 6.5 12 13 4.5" fill="none" stroke="currentColor" strokeWidth="2" />
        </svg>
        Copied
      </span>
    </span>
  );
}
