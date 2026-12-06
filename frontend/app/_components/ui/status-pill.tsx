import type { ListStatus } from "../../_lib/types";

const LABEL: Record<ListStatus, string> = {
  processing: "Processing",
  completed: "Completed",
  failed: "Failed",
  other: "Unknown",
};

const TONE: Record<ListStatus, string> = {
  other: "border-line bg-surface text-ink",
  processing: "border-line bg-sunk text-ink",
  completed: "border-success-line bg-success-wash text-success",
  failed: "border-mark-unsaid-line bg-mark-unsaid text-mark-unsaid-ink",
};

function Shape({ status }: { status: ListStatus }) {
  const props = { width: 14, height: 14, viewBox: "0 0 14 14", "aria-hidden": true, focusable: false } as const;
  if (status === "completed") {
    return (
      <svg {...props}>
        <path d="M2.5 7.5 5.5 10.5 11.5 3.5" fill="none" stroke="currentColor" strokeWidth="2" />
      </svg>
    );
  }
  if (status === "other") {
    return (
      <svg {...props}>
        <rect x="3" y="3" width="8" height="8" fill="none" stroke="currentColor" strokeWidth="2" />
      </svg>
    );
  }
  if (status === "failed") {
    return (
      <svg {...props}>
        <path d="M3 3 11 11M11 3 3 11" fill="none" stroke="currentColor" strokeWidth="2" />
      </svg>
    );
  }
  return (
    <svg {...props}>
      <circle className="a-dot a-dot-1" cx="2.5" cy="7" r="1.6" fill="currentColor" />
      <circle className="a-dot a-dot-2" cx="7" cy="7" r="1.6" fill="currentColor" />
      <circle className="a-dot a-dot-3" cx="11.5" cy="7" r="1.6" fill="currentColor" />
    </svg>
  );
}

/** Words and a shape, never colour alone. */
export function StatusPill({ status, text }: { status: ListStatus; text?: string }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1.5 rounded-[4px] border px-2 py-0.5 text-[0.8125rem] font-semibold ${TONE[status]}`}
    >
      <Shape status={status} />
      {text ?? LABEL[status]}
    </span>
  );
}
