"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";

type Props = {
  open: boolean;
  onClose: () => void;
  title: string;
  /** Stop Esc and a backdrop click closing it, for example while a request runs. */
  locked?: boolean;
  /** The id of the text that explains the dialog, read out after the title. */
  describedBy?: string;
  children: ReactNode;
};

/**
 * A native dialog opened with showModal(): the browser traps focus, makes the
 * page behind inert and puts focus back on the button that opened it.
 */
export function Dialog({ open, onClose, title, locked, describedBy, children }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      aria-describedby={describedBy}
      className="a-dialog"
      onCancel={(e) => {
        if (locked) e.preventDefault();
      }}
      onClose={onClose}
      onClick={(e) => {
        if (e.target === ref.current && !locked) ref.current?.close();
      }}
    >
      <div className="p-5 sm:p-6">
        <h2 id={titleId} className="mb-3 text-[1.25rem] leading-tight font-semibold">
          {title}
        </h2>
        {children}
      </div>
    </dialog>
  );
}
