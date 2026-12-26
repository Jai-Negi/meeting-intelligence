// Heights are fixed so the strip is calm and the same every time.
const HEIGHTS = [
  30, 52, 38, 70, 46, 84, 60, 36, 74, 50, 92, 64, 40, 78, 56, 88, 44, 68, 34, 80, 58, 72, 42, 86, 54, 66, 32, 76,
];

/** A strip of bars. Bars turn light as the real upload percent passes them. Decoration only. */
export function AudioBars({ percent }: { percent: number | null }) {
  const lit = percent === null ? 0 : Math.floor((percent / 100) * HEIGHTS.length);
  return (
    <svg
      viewBox={`0 0 ${HEIGHTS.length * 10} 100`}
      preserveAspectRatio="none"
      aria-hidden="true"
      focusable="false"
      className="h-full w-full"
    >
      {HEIGHTS.map((h, i) => (
        <rect
          key={i}
          x={i * 10 + 2}
          y={50 - h / 2}
          width={6}
          height={h}
          rx={1}
          className="a-bar"
          style={{ fill: i < lit ? "var(--on-primary)" : "var(--on-primary-soft)" }}
          fillOpacity={i < lit ? 1 : 0.28}
        />
      ))}
    </svg>
  );
}
