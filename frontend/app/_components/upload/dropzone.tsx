"use client";

import { useEffect, useRef, useState, type DragEvent } from "react";

import { truncateMiddle } from "../../_lib/format";
import { allowedExtensions, formatList, limitText } from "../../_lib/health";
import { cancelUpload, resetUpload, startUpload, useUploadState } from "../../_lib/upload-store";
import { useUploadHealthNote } from "./use-upload-note";
import { AudioBars } from "./audio-bars";
import { UploadProgress } from "./upload-progress";

/** The upload desk: a spruce panel with a real button, drag and drop, and bars that fill with the upload. */
export function Dropzone() {
  const state = useUploadState();
  const { provider, maxUploadMb, note, unreachable, retry } = useUploadHealthNote();
  const input = useRef<HTMLInputElement>(null);
  const depth = useRef(0);
  const [over, setOver] = useState(false);
  const [multi, setMulti] = useState<string | null>(null);
  const extensions = allowedExtensions(provider);
  const limit = limitText(maxUploadMb);
  const uploading = state.phase === "uploading";
  const percent = uploading && state.total > 0 ? Math.round((state.loaded / state.total) * 100) : null;

  // A drop that misses the panel must not make the browser open the file.
  useEffect(() => {
    const stop = (e: Event) => e.preventDefault();
    window.addEventListener("dragover", stop);
    window.addEventListener("drop", stop);
    return () => {
      window.removeEventListener("dragover", stop);
      window.removeEventListener("drop", stop);
    };
  }, []);

  const take = (files: FileList | null) => {
    const file = files?.[0];
    if (!file) return;
    setMulti(files.length > 1 ? `Only one recording at a time. Using ${file.name}.` : null);
    void startUpload(file);
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    depth.current = 0;
    setOver(false);
    if (!uploading) take(e.dataTransfer.files);
  };

  return (
    <div>
      <section
        id="upload"
        aria-labelledby="upload-h"
        data-over={over || undefined}
        className="a-panel on-primary"
        onDragEnter={(e) => {
          e.preventDefault();
          depth.current += 1;
          setOver(true);
        }}
        onDragLeave={() => {
          depth.current = Math.max(0, depth.current - 1);
          if (depth.current === 0) setOver(false);
        }}
        onDragOver={(e) => e.preventDefault()}
        onDrop={onDrop}
      >
        <div className="min-w-0">
          {uploading ? (
            <UploadProgress file={state.file} loaded={state.loaded} total={state.total} onCancel={cancelUpload} />
          ) : (
            <>
              <h2 id="upload-h" className="text-[1.75rem] leading-tight font-[650] tracking-[-0.015em]">
                {over ? "Drop to upload" : "Upload a meeting"}
              </h2>
              <p className="mt-1.5 max-w-[44ch] text-on-primary-soft">
                {over
                  ? "Let go to start the upload."
                  : "We transcribe the recording and write up what was agreed."}
              </p>
              <input
                ref={input}
                type="file"
                tabIndex={-1}
                aria-hidden="true"
                className="sr-only"
                accept={extensions.join(",")}
                onChange={(e) => {
                  take(e.target.files);
                  e.target.value = "";
                }}
              />
              <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2">
                <button
                  type="button"
                  onClick={() => input.current?.click()}
                  className="press inline-flex min-h-12 items-center rounded-[4px] bg-on-primary px-5 text-base font-semibold text-primary-deep active:scale-[0.97]"
                >
                  Choose a recording
                </button>
                <span className="text-on-primary-soft">or drop it here</span>
              </div>
              {unreachable && (
                <p role="status" className="mt-4 text-[0.9375rem]">
                  The server cannot be reached right now. You can still try to upload.{" "}
                  <button type="button" onClick={retry} className="inline-flex min-h-11 items-center font-semibold text-on-primary underline underline-offset-4">
                    Check again
                  </button>
                </p>
              )}
              <p className="mt-4 text-[0.8125rem] text-on-primary-soft">
                Accepted: {formatList(extensions)}.{limit ? ` ${limit}` : ""}
                {note ? ` ${note}.` : ""}
              </p>
            </>
          )}
        </div>
        <div className="a-bars" aria-hidden="true">
          <AudioBars percent={percent} />
        </div>
      </section>
      {/* Always rendered (never display:none), so screen readers treat it as a live region and announce the notice */}
      <p role="status" className={multi ? "mt-2 text-[0.9375rem] text-ink-soft" : ""}>
        {multi ?? ""}
      </p>
      {state.phase === "error" && (
        <div role="alert" className="mt-3 rounded-[4px] border border-l-[3px] border-mark-unsaid-line border-l-mark-unsaid-ink bg-mark-unsaid p-3 text-[0.9375rem]">
          <p className="font-semibold text-mark-unsaid-ink" title={state.file.name}>
            {state.unsure ? "Not sure this uploaded: " : "Could not upload "}{truncateMiddle(state.file.name, 40)}
          </p>
          <p className="mt-0.5">{state.message}</p>
          {state.formats && <p className="mt-0.5 text-ink-soft">Accepted formats: {formatList(extensions)}.</p>}
          <div className="mt-2 flex flex-wrap gap-2">
            {state.unsure && (
              <button
                type="button"
                onClick={() => window.dispatchEvent(new Event("library:reload"))}
                className="press min-h-11 rounded-[4px] border border-line-strong bg-surface px-4 font-semibold active:scale-[0.97]"
              >
                Check my meetings
              </button>
            )}
            {state.retry && (
              <button
                type="button"
                onClick={() => void startUpload(state.file)}
                className="press min-h-11 rounded-[4px] bg-primary px-4 font-semibold text-on-primary active:scale-[0.97]"
              >
                Try again
              </button>
            )}
            <button
              type="button"
              onClick={() => resetUpload()}
              className="press min-h-11 rounded-[4px] border border-line-strong bg-surface px-4 font-semibold active:scale-[0.97]"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
