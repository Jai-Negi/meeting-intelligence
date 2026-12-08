import type { CSSProperties } from "react";

import { MARK_LABEL, MarkIcon } from "../../_components/ui/marker";
import { CARDS, EMAIL, FILE_LENGTH, FILE_NAME, FLAG, MEETING_NAME, ROWS, TABS } from "./story-data";

/** Where in the 96 seconds each row sits, as a fraction. The playhead reaches a row as it is read out. */
const ROW_AT = [0.34, 0.44, 0.57, 0.83];
const SLOTS = [
  { kind: "action", label: "Actions" },
  { kind: "decision", label: "Decisions" },
  { kind: "action", label: "Actions" },
] as const;
const BARS = Array.from({ length: 40 }, (_, j) => j);
/** Fixed, calm bar heights (percent). */
const BAR_H = [38, 62, 46, 78, 54, 90, 66, 42, 80, 58, 94, 70, 48, 84, 60, 92, 50, 74, 40, 86, 64, 76, 44, 88, 56, 72, 36, 82, 52, 68, 46, 78, 60, 90, 42, 70, 54, 84, 48, 66];

function style(vars: Record<string, string | number>): CSSProperties {
  return vars as CSSProperties;
}

/**
 * The hero object: a copy of the meeting desk built from real DOM. It has no state of its own.
 * Every moving part reads the scene progress custom properties (--s1 to --s6) set by story.css,
 * so the scroll driver writes one number and CSS does the rest.
 *
 * 3D rules: nothing from the lifted rows up to the camera may use overflow, filter, mix-blend-mode,
 * isolation or an opacity below 1 while a row is lifted, because each of those flattens preserve-3d.
 * Corners are rounded on the boxes themselves, never by clipping the window.
 */
export function StoryWindow({ scene }: { scene: number }) {
  // Only the live window (scene 1's copy) is driven by the scroll driver; it finds these by data-sn.
  const sn = (scenes: string) => (scene === 1 ? scenes : undefined);
  return (
    <div className="story-win" data-scene={scene} aria-hidden="true" inert>
      <div className="sw-strip">
        <span className="sw-brand">
          Meeting <span>Intelligence</span>
        </span>
        <span className="sw-name">{MEETING_NAME}</span>
        <span className="sw-tabs">
          {TABS.map((t) => (
            <span key={t} data-sn={t === "Actions" || t === "Email" ? sn("5") : undefined}>
              {t}
            </span>
          ))}
        </span>
      </div>

      <div className="sw-body">
        <div className="sw-rail">
          {SLOTS.map((slot, i) => (
            <span key={i} className="sw-slot" data-sn={sn("3")}>
              <span className="sw-slot-label">
                <MarkIcon kind={slot.kind} />
                {slot.label}
              </span>
              <i />
              <i />
            </span>
          ))}
          {CARDS.map((c, i) => (
            <div key={c.title} className="sw-card" data-k={i} data-kind={c.kind} data-sn={sn(i === 2 ? "3 4 5" : "3 5")}>
              <span className="sw-card-label">
                <MarkIcon kind={c.kind} />
                {MARK_LABEL[c.kind]}
              </span>
              <span className="sw-card-text">
                <span className="sw-card-title">{c.title}</span>
                {c.meta.length > 0 && (
                  <span className="sw-card-meta">
                    {c.meta.map((m) => (
                      <span key={m} className={m === "Owner: Marcus" ? "sw-owner" : undefined}>
                        {m}
                      </span>
                    ))}
                  </span>
                )}
              </span>
            </div>
          ))}

          {CARDS.slice(0, 2).map((c, i) => (
            <span key={`g-${c.title}`} className="sw-ghost" data-k={i} data-kind={c.kind} data-sn={sn("3")}>
              <MarkIcon kind={c.kind} />
              <span>{ROWS[i].mark?.text}</span>
            </span>
          ))}
          {[0, 1].map((i) => (
            <span key={`c-${i}`} className="sw-conn" data-k={i} data-sn={sn("3 5")} />
          ))}

          <div className="sw-flag" data-k="2" data-sn={sn("4 5")}>
            <MarkIcon kind="unsaid" />
            <span>
              <strong>{FLAG.title}</strong>
              <span>{FLAG.detail}</span>
            </span>
          </div>
        </div>

        <div className="sw-pane">
          <div className="sw-view sw-transcript" data-sn={sn("5")}>
            <div className="sw-player">
              <div className="sw-file">
                <span>{FILE_NAME}</span>
                <span className="clock">{FILE_LENGTH}</span>
              </div>
              <div className="sw-wave" data-sn={sn("1 2")}>
                {["a", "b", "c"].map((l) => (
                  <div key={l} className="sw-bars" data-l={l}>
                    {BARS.map((j) => (
                      <i key={j} style={{ height: `${BAR_H[j]}%` }} />
                    ))}
                  </div>
                ))}
                <b className="sw-head" />
              </div>
            </div>

            <div className="sw-rows">
              {ROWS.map((r, i) => (
                <p key={r.time} className="sw-row" data-k={i} data-sn={sn(i < 2 ? "2 3" : "2")} style={style({ "--f": ROW_AT[i] })}>
                  <span className="sw-time clock">{r.time}</span>
                  <span className="sw-said said">
                    {r.before}
                    {r.mark && (
                      <span className="sw-mk" data-kind={r.mark.kind} data-k={i} data-sn={sn("3")}>
                        <MarkIcon kind={r.mark.kind} />
                        {r.mark.text}
                      </span>
                    )}
                    {r.after}
                  </span>
                </p>
              ))}
            </div>
            <span className="sw-scan" data-sn={sn("4")} />
          </div>

          <div className="sw-view sw-email" data-sn={sn("5")}>
            <p className="sw-subject">{EMAIL.subject}</p>
            <div className="sw-letter">
              {EMAIL.lines.map((line, i) => (
                <p key={i} style={style({ "--i": i })}>
                  {line}
                </p>
              ))}
            </div>
            <div className="sw-actions">
              <span data-primary="">{EMAIL.actions[0]}</span>
              <span>{EMAIL.actions[1]}</span>
              <span>{EMAIL.actions[2]}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
