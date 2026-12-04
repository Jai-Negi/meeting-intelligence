const HAS_ZONE = /(?:[zZ]|[+-]\d{2}:?\d{2})$/;

/**
 * The backend stores UTC but sends times without a zone marker, which a
 * browser would read as local time. Add the Z when there is no offset.
 */
export function parseUtc(value: string): Date {
  return new Date(HAS_ZONE.test(value) ? value : `${value}Z`);
}

const WHEN = new Intl.DateTimeFormat("en-AU", {
  weekday: "short",
  day: "numeric",
  month: "short",
  hour: "numeric",
  minute: "2-digit",
  hour12: true,
});

/** For example "Thu 4 Dec, 2:15 pm", in the viewer's time zone. */
export function formatWhen(value: string): string {
  const date = parseUtc(value);
  if (Number.isNaN(date.getTime())) return "Unknown time";
  const parts = Object.fromEntries(WHEN.formatToParts(date).map((p) => [p.type, p.value]));
  const period = (parts.dayPeriod ?? "").toLowerCase().replace(/\./g, "");
  return `${parts.weekday} ${parts.day} ${parts.month}, ${parts.hour}:${parts.minute} ${period}`;
}

/** Seconds as m:ss, or h:mm:ss from one hour up. */
export function formatClock(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const ss = String(s).padStart(2, "0");
  return h > 0 ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

/** Reads "2:14" or "1:02:14". Anything else is not a time, so null. */
export function parseClock(value: string | null): number | null {
  if (!value) return null;
  const match = /^(?:(\d{1,2}):)?(\d{1,2}):(\d{2})$/.exec(value.trim());
  if (!match) return null;
  const [, h, m, s] = match;
  if (Number(s) > 59 || (h !== undefined && Number(m) > 59)) return null;
  return Number(h ?? 0) * 3600 + Number(m) * 60 + Number(s);
}
