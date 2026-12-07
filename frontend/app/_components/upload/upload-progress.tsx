import { useEffect, useRef } from "react";

import { formatBytes, truncateMiddle } from "../../_lib/format";

type Props = { file: File; loaded: number; total: number; onCancel: () => void };

/** A real progress bar from the browser's upload events. At 100 percent it says it is saving. */
export function UploadProgress({ file, loaded, total, onCancel }: Props) {
  const percent = total > 0 ? Math.min(100, Math.round((loaded / total) * 100)) : 0;
  const saving = percent >= 100;
  const heading = useRef<HTMLHeadingElement>(null);

  // The drop panel just changed into this one: keyboard and screen reader users start here.
  useEffect(() => heading.current?.focus(), []);
  return (
    <div aria-busy="true">
      <h2 ref={heading} id="upload-h" tabIndex={-1} className="text-[1.5rem] leading-tight font-semibold" title={file.name} aria-label={file.name}>
        {truncateMiddle(file.name, 44)}
      </h2>
      <div
        role="progressbar"
        aria-label={`Uploading ${file.name}`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={saving ? undefined : percent}
        aria-valuetext={saving ? "Saving the recording" : `${percent} percent`}
        className="mt-4 h-2 overflow-hidden rounded-[2px] bg-primary-deep"
      >
        <div className={`h-full bg-on-primary ${saving ? "a-saving" : ""}`} style={{ width: saving ? "100%" : `${percent}%` }} />
      </div>
      <p className="clock mt-3 text-[0.9375rem] text-on-primary-soft">
        {saving ? "Saving the recording" : `Uploading ${percent} percent, ${formatBytes(loaded)} of ${formatBytes(total)}`}
      </p>
      <button
        type="button"
        onClick={onCancel}
        className="press mt-4 inline-flex min-h-11 items-center rounded-[4px] border border-on-primary-soft px-4 text-[0.9375rem] font-semibold active:scale-[0.97]"
      >
        Cancel
      </button>
    </div>
  );
}
