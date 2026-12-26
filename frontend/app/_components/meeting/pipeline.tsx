"use client";

import { useEffect, useRef, useState } from "react";

import { useAnnounce } from "../ui/toast";

type State = "done" | "active" | "waiting";

const CHIPS = ["Action items", "Decisions", "Timeline", "Summary"];

// The tick, the pulse and the empty circle only show the state; this says it to screen readers
const SAID: Record<State, string> = { done: "done", active: "in progress", waiting: "not started" };

function Said({ state }: { state: State }) {
  return <span className="sr-only">{`, ${SAID[state]}`}</span>;
}

function Node({ state, animate }: { state: State; animate: boolean }) {
  return (
    <span className="a-node" data-state={state} data-animate={animate && state === "done" ? "" : undefined} aria-hidden="true">
      {state === "done" ? (
        <svg width="12" height="12" viewBox="0 0 12 12" focusable="false">
          <path d="M2 6.5 5 9.5 10 3" fill="none" stroke="currentColor" strokeWidth="2" />
        </svg>
      ) : state === "active" ? (
        <i />
      ) : null}
    </span>
  );
}

/**
 * Where the meeting is, from the one thing the server tells us: whether the transcript exists yet.
 * Uploaded is always done (the meeting exists). Nothing here is a percentage or an invented step.
 * The four chips are the four write-ups made together in the analysing step.
 */
export function Pipeline({ transcribing }: { transcribing: boolean }) {
  // Motion only for a change seen on this page, never for the state it opens in.
  const [openedTranscribing] = useState(transcribing);
  const animate = transcribing !== openedTranscribing;

  // Say it once when the meeting moves on while this page is open. The first render stays silent.
  const announce = useAnnounce();
  const was = useRef(transcribing);
  useEffect(() => {
    if (was.current && !transcribing) announce("Transcribed. Now analysing the transcript.", { visible: false });
    was.current = transcribing;
  }, [transcribing, announce]);

  const transcribeState: State = transcribing ? "active" : "done";
  const analyseState: State = transcribing ? "waiting" : "active";

  return (
    <div>
      <ol className="a-pipe" aria-label="Meeting progress">
        <li data-state="done">
          <Node state="done" animate={false} />
          <span>
            Uploaded
            <Said state="done" />
          </span>
        </li>
        <li data-state={transcribeState} aria-current={transcribing ? "step" : undefined}>
          <span className="a-line" aria-hidden="true" data-fill={transcribing ? undefined : ""} data-travel={transcribing ? "" : undefined} />
          <Node state={transcribeState} animate={animate} />
          <span className={transcribing ? "font-semibold" : ""}>
            Transcribing
            <Said state={transcribeState} />
          </span>
        </li>
        <li data-state={analyseState} aria-current={transcribing ? undefined : "step"}>
          <span className="a-line" aria-hidden="true" data-travel={transcribing ? undefined : ""} />
          <Node state={analyseState} animate={animate} />
          <span className={transcribing ? "text-ink-soft" : "font-semibold"}>
            Analysing
            <Said state={analyseState} />
          </span>
        </li>
      </ol>
      {!transcribing && (
        <ul className="a-chips" aria-label="Written together in this step">
          {CHIPS.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
