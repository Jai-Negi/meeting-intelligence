export type ScrollDriverOptions = {
  /** The tall element. Its position over the viewport is the timeline. */
  track: HTMLElement;
  /** The pinned stage: gets --p and data-live, and gives the pinned height. */
  stage: HTMLElement;
  /** The element that carries the camera values. */
  camera: HTMLElement;
  scenes: number;
  /** Called once if progress cannot be computed, so the caller can fall back to the static layout. */
  onFail: (reason: string) => void;
};

// How each camera value changes across the scenes. The camera is a running sum of these, each eased.
const START = { rx: 0, ry: 0, sc: 0.96, tx: 0, ty: 0.02 };
const DELTA = {
  rx: [0, 3, -1, -2, 0, 0],
  ry: [0, -10, 4, 10, -4, 0],
  sc: [0.04, 0.12, -0.06, 0.04, -0.06, -0.44],
  tx: [0, -0.06, 0.03, 0.07, -0.04, 0],
  ty: [-0.02, 0, 0, 0, 0, -0.12],
};
const KEYS = ["rx", "ry", "sc", "tx", "ty"] as const;

const ease = (s: number) => s * s * (3 - 2 * s);
const clamp = (v: number) => Math.min(1, Math.max(0, v));

/**
 * Turns scroll position into progress numbers and writes each one only where it is used.
 * The camera values go on `camera`. Scene progress --s1 to --s6 goes on the elements that carry
 * data-sn="n" (a list of scene numbers), so a change restyles a handful of elements, not the page.
 * One passive scroll listener, one rAF per frame, one getBoundingClientRect per frame, and no work
 * while the track is off screen.
 */
export function startScrollDriver({ track, stage, camera, scenes, onFail }: ScrollDriverOptions): () => void {
  const targets: HTMLElement[][] = Array.from({ length: scenes + 1 }, () => []);
  for (const el of stage.querySelectorAll<HTMLElement>("[data-sn]")) {
    for (const n of (el.dataset.sn ?? "").split(" ")) {
      const i = Number(n);
      if (i >= 1 && i <= scenes) targets[i].push(el);
    }
  }

  let queued = false;
  let raf = 0;
  let visible = true;
  let last = -1;
  let reading = false;
  let travel = 1;
  const lastScene: number[] = Array(scenes + 1).fill(-1);
  const lastCam: number[] = Array(KEYS.length).fill(NaN);

  const measure = () => {
    travel = Math.max(1, track.offsetHeight - stage.clientHeight);
  };

  let failed = false;
  const fail = (reason: string) => {
    if (failed) return;
    failed = true;
    onFail(reason);
  };

  const write = (raw: number) => {
    if (!Number.isFinite(raw)) return fail("scroll progress is not a number");
    const p = Math.round(clamp(raw) * 1000) / 1000;
    if (p === last) return;
    last = p;
    stage.style.setProperty("--p", String(p));

    // The waveform pulses only while the file is being read (scene 1). One attribute, flipped at the edges.
    const nowReading = p < 1 / scenes;
    if (nowReading !== reading) {
      reading = nowReading;
      stage.toggleAttribute("data-reading", reading);
    }

    const s: number[] = [0];
    for (let n = 1; n <= scenes; n++) {
      const v = Math.round(clamp(p * scenes - (n - 1)) * 1000) / 1000;
      s.push(v);
      if (v === lastScene[n]) continue;
      lastScene[n] = v;
      for (const el of targets[n]) el.style.setProperty(`--s${n}`, String(v));
    }

    // The last scene eases over its first 40%, so the window has settled before the figures arrive.
    const eased = s.slice(1).map((v, i) => ease(i === scenes - 1 ? clamp(v / 0.4) : v));
    KEYS.forEach((key, k) => {
      let v = START[key];
      eased.forEach((e, i) => (v += DELTA[key][i] * e));
      v = Math.round(v * 10000) / 10000;
      if (v === lastCam[k]) return;
      lastCam[k] = v;
      camera.style.setProperty(`--${key}`, String(v));
    });
  };

  const frame = () => {
    queued = false;
    if (!visible || failed) return;
    if (!(travel > 1)) return fail("the story track has no scroll distance");
    write(-track.getBoundingClientRect().top / travel);
  };

  const request = () => {
    if (queued) return;
    queued = true;
    raf = requestAnimationFrame(frame);
  };

  const observer = new IntersectionObserver(
    (entries) => {
      visible = entries[entries.length - 1].isIntersecting;
      if (visible) {
        stage.setAttribute("data-live", "");
        request();
      } else {
        stage.removeAttribute("data-live");
        // Settle on the nearer end so the stage is right when the track is scrolled past or back.
        write(track.getBoundingClientRect().top > 0 ? 0 : 1);
      }
    },
    { rootMargin: "120px 0px" },
  );
  const resize = new ResizeObserver(() => {
    measure();
    request();
  });

  measure();
  stage.setAttribute("data-live", "");
  window.addEventListener("scroll", request, { passive: true });
  observer.observe(track);
  resize.observe(track);
  request();

  return () => {
    window.removeEventListener("scroll", request);
    observer.disconnect();
    resize.disconnect();
    cancelAnimationFrame(raf);
    stage.removeAttribute("data-live");
    stage.removeAttribute("data-reading");
    stage.style.removeProperty("--p");
    for (let n = 1; n <= scenes; n++) for (const el of targets[n]) el.style.removeProperty(`--s${n}`);
    for (const key of KEYS) camera.style.removeProperty(`--${key}`);
  };
}
