import type { ReactNode } from "react";

type Props = { id: string; title: string; count?: number; actions?: ReactNode; children: ReactNode };

/** A titled block of the results with room for tools on the right. */
export function Section({ id, title, count, actions, children }: Props) {
  return (
    <section id={id} tabIndex={-1} aria-labelledby={`${id}-h`} className="a-section">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-x-4 gap-y-2">
        <h2 id={`${id}-h`} className="text-[1.375rem] leading-tight font-semibold">
          {title}
          {count !== undefined && <span className="ml-2 text-[1rem] font-medium text-ink-soft">{count}</span>}
        </h2>
        {actions}
      </div>
      {children}
    </section>
  );
}

type EmptyProps = { what: string; failedReason: string | undefined; none: string; unreadable?: number };

/** None found and could not be extracted are different things, and say so. */
export function SectionEmpty({ what, failedReason, none, unreadable = 0 }: EmptyProps) {
  if (failedReason !== undefined) {
    return (
      <div className="rounded-[4px] border border-line bg-sunk p-3 text-[0.9375rem]">
        <p className="font-semibold">The {what} could not be extracted.</p>
        {failedReason && <p className="mt-0.5 text-ink-soft">{failedReason}</p>}
        <p className="mt-1 text-ink-soft">Retry is only available when a meeting fails completely.</p>
      </div>
    );
  }
  if (unreadable > 0) {
    return <p className="text-ink-soft">The {what} could not be read. The server sent them in a form this page does not understand.</p>;
  }
  return <p className="text-ink-soft">{none}</p>;
}
