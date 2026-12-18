import type { CSSProperties } from "react";

import { MarkIcon } from "../../_components/ui/marker";
import { CAPTIONS, EVAL_HREF, FIGURES, SCENE_DESC } from "./story-data";
import { StoryDriver } from "./story-driver";
import { StoryWindow } from "./story-window";
import "./story.css";
import "./story-pinned.css";

const SCENES = [1, 2, 3, 4, 5, 6] as const;

function vars(v: Record<string, string | number>): CSSProperties {
  return v as CSSProperties;
}

/**
 * The pinned scroll story. The markup is the static sequence: six scenes, each with a caption and a
 * window at its end state. On a wide screen with motion allowed, once the scroll driver has started and marked
 * the section data-pinned, story-pinned.css pins one stage and the driver feeds it a progress number. The static
 * sequence needs no script, so it stays readable if the driver never loads.
 */
export function Story() {
  return (
    <>
      <section id="how" aria-labelledby="story-title" className="story on-stage">
        <StoryDriver />
        <div className="story-track" data-story-track>
          <span id="numbers" className="story-anchor" aria-hidden="true" />
          <div className="story-pin">
            <div className="story-stage" data-story-stage data-scene="1">
              <header className="story-head">
                <h2 id="story-title">How it works</h2>
                <div className="story-ticks" aria-hidden="true">
                  {SCENES.map((n) => (
                    <i key={n} data-sn={n} />
                  ))}
                </div>
              </header>

              <div className="story-scenes">
                {SCENES.map((n) => (
                  <div
                    key={n}
                    className="story-scene"
                    data-scene={n}
                    role="group"
                    aria-labelledby={`cap-${n}`}
                    aria-describedby={SCENE_DESC[n] ? `desc-${n}` : undefined}
                    style={vars({ "--end": (n / 6).toFixed(7) })}
                  >
                    {n < 6 && (
                      <div className="story-persp">
                        <div className="story-cam" data-story-cam>
                          <StoryWindow scene={n} />
                        </div>
                      </div>
                    )}
                    <h3 className="story-cap" id={`cap-${n}`} data-sn={n}>
                      {CAPTIONS[n - 1]}
                    </h3>
                    {SCENE_DESC[n] && (
                      <p id={`desc-${n}`} hidden>
                        {SCENE_DESC[n]}
                      </p>
                    )}
                    {n === 6 && <Figures />}
                  </div>
                ))}
              </div>

              <p className="story-annot" aria-hidden="true" data-sn="4 5">
                Marcus: 0 matches
              </p>
            </div>
          </div>
        </div>
      </section>
      <div className="story-after">
        <div className="mx-auto max-w-[1200px] px-5 py-3 sm:px-8 lg:px-10">
          <a className="story-link" href={EVAL_HREF}>
            Read the evaluation write-up
          </a>
        </div>
      </div>
    </>
  );
}

function Figures() {
  return (
    <div className="story-proof">
      <dl className="story-figs">
        {FIGURES.map((f) => (
          <div key={f.label} className="story-fig" data-weakest={f.weakest ? "" : undefined} data-sn="6" style={vars({ "--k": f.k })}>
            <dt>
              {f.weakest && <MarkIcon kind="unsaid" />}
              {f.label}
              {f.weakest && <span className="story-weak"> (weakest)</span>}
            </dt>
            <dd>
              <Value value={f.value} count={f.count} />
            </dd>
          </div>
        ))}
      </dl>
      <p className="story-note" data-sn="6">
        Generated, short and clean. Real meetings are likely harder.
      </p>
    </div>
  );
}

/**
 * The final text is always real text. On the pinned stage the first number is hidden visually and an
 * odometer of digit cells (aria-hidden, drawn with generated content) rolls to the same number.
 */
function Value({ value, count }: { value: string; count: number }) {
  if (count === 0) return <>{value}</>;
  const digits = String(count);
  const from = value.includes("(") ? value.indexOf("(") + 1 : 0;
  return (
    <>
      {value.slice(0, from)}
      <span className="story-n">{digits}</span>
      <span className="story-odo" aria-hidden="true">
        {[...digits].map((d, i) => (
          <i key={i} className="story-d" style={vars({ "--d": d })} />
        ))}
      </span>
      {value.slice(from + digits.length)}
    </>
  );
}
