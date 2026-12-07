"use client";

import { useState } from "react";

import { ApiError, deleteMeeting } from "../../_lib/api";
import { sentence } from "../../_lib/format";
import { Button } from "../ui/button";
import { Dialog } from "../ui/dialog";
import { useAnnounce } from "../ui/toast";

type Props = {
  /** The meeting to delete, or null when the dialog is closed. */
  target: { id: string; name: string } | null;
  onClose: () => void;
  /** Called once it is gone, including when the server says it was already gone. */
  onDeleted: (id: string) => void;
};

/** Confirms, then deletes. The reason for any refusal stays in the dialog. */
export function DeleteDialog({ target, onClose, onDeleted }: Props) {
  const announce = useAnnounce();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const close = () => {
    if (busy) return;
    setError(null);
    onClose();
  };

  const confirm = async () => {
    if (!target || busy) return;
    setBusy(true);
    setError(null);
    try {
      await deleteMeeting(target.id);
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 404)) {
        setBusy(false);
        setError(
          err instanceof ApiError ? sentence(err.message) : "Could not reach the server. Nothing was deleted.",
        );
        return;
      }
    }
    setBusy(false);
    announce("Meeting deleted");
    onDeleted(target.id);
  };

  return (
    <Dialog open={target !== null} onClose={close} title="Delete this meeting?" locked={busy} describedBy="delete-desc">
      <p className="font-semibold [overflow-wrap:anywhere]">{target?.name}</p>
      <p id="delete-desc" className="mt-2 text-ink-soft">
        This removes the transcript, results and the saved recording. This cannot be undone.
      </p>
      {error && (
        <p role="alert" className="mt-3 rounded-[4px] border border-mark-unsaid-line bg-mark-unsaid p-3 text-[0.9375rem] text-mark-unsaid-ink">
          {error}
        </p>
      )}
      <div className="mt-5 flex flex-wrap justify-end gap-2">
        <button
          type="button"
          autoFocus
          onClick={close}
          className="press min-h-11 rounded-[4px] border border-line-strong bg-surface px-4 font-semibold active:scale-[0.97]"
        >
          Cancel
        </button>
        <Button
          variant="quiet"
          aria-disabled={busy}
          onClick={() => void confirm()}
          className="!min-h-11 !border-danger !bg-danger !text-white"
        >
          {busy ? "Deleting" : "Delete meeting"}
        </Button>
      </div>
    </Dialog>
  );
}
