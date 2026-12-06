import Link from "next/link";

/** The name with a highlighter over one word, the way the product marks things. */
// The tone prop is the old API, accepted and ignored for one step while callers drop it.
export function Wordmark(props: { tone?: "petrol" | "ground" } = {}) {
  void props;
  return (
    <Link
      href="/"
      aria-label="Meeting Intelligence"
      className="inline-flex min-h-11 flex-wrap items-center gap-x-[0.3em] text-[1.0625rem] font-bold tracking-[-0.01em] text-ink"
    >
      Meeting
      <span className="mk mk-action !px-[0.25em] !py-[0.02em]">Intelligence</span>
    </Link>
  );
}
