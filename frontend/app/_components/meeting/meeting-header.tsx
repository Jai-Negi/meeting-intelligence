import Link from "next/link";

import { languageName, plural } from "../../_lib/format";
import { formatClock, formatWhen } from "../../_lib/time";
import type { JobStatus } from "../../_lib/types";
import { StatusPill } from "../ui/status-pill";

type Props = {
  name: string;
  status: JobStatus;
  createdAt: string | null;
  language: string | null;
  lines: number;
  duration: number | null;
  onDelete?: () => void;
};

/** The file name, when it was uploaded, and the facts that are known. */
export function MeetingHeader({ name, status, createdAt, language, lines, duration, onDelete }: Props) {
  const facts = [
    createdAt ? `Uploaded ${formatWhen(createdAt)}` : null,
    languageName(language),
    lines > 0 ? plural(lines, "line") : null,
    duration && status === "completed" ? `Transcript to ${formatClock(duration)}` : null,
  ].filter(Boolean);
  return (
    <header className="mb-3">
      <Link href="/app" className="inline-flex min-h-11 items-center text-[0.9375rem] font-semibold underline underline-offset-4">
        All meetings
      </Link>
      <div>
        <h1 tabIndex={-1} title={name} className="a-clamp min-w-0 max-w-full text-[1.75rem] leading-[1.15] font-[650] tracking-[-0.015em] outline-none sm:text-[2rem]">
          {name}
        </h1>
      </div>
      <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[0.9375rem] text-ink-soft">
        <StatusPill status={status} />
        {facts.map((f) => (
          <span key={f}>{f}</span>
        ))}
        {onDelete && (
          <button
            type="button"
            onClick={onDelete}
            className="press -my-1 inline-flex min-h-11 items-center rounded-[4px] px-2 font-semibold text-ink-soft underline underline-offset-4 active:scale-[0.97]"
          >
            Delete
          </button>
        )}
      </p>
    </header>
  );
}
