/** 8.4 MB style size for the upload line. */
export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  const mb = bytes / (1024 * 1024);
  return `${mb < 10 ? mb.toFixed(1) : Math.round(mb)} MB`;
}

/** Keeps both ends of a long name: "Quarterly pl...final.m4a". */
export function truncateMiddle(name: string, max = 40): string {
  if (name.length <= max) return name;
  const keep = max - 1;
  const head = Math.ceil(keep * 0.6);
  return `${name.slice(0, head)}…${name.slice(name.length - (keep - head))}`;
}

/** A server message starts with a capital and ends with a full stop. */
export function sentence(message: string): string {
  const text = message.trim();
  if (!text) return text;
  const cased = text.charAt(0).toUpperCase() + text.slice(1);
  return /[.!?]$/.test(cased) ? cased : `${cased}.`;
}

const RELATIVE = new Intl.RelativeTimeFormat("en-AU", { numeric: "auto" });

/** "2 hours ago", "yesterday". Empty when the time is unknown. */
export function relativeTime(date: Date, now = Date.now()): string {
  const diff = (date.getTime() - now) / 1000;
  if (Number.isNaN(diff)) return "";
  const steps: [Intl.RelativeTimeFormatUnit, number][] = [
    ["day", 86400],
    ["hour", 3600],
    ["minute", 60],
  ];
  for (const [unit, size] of steps) {
    if (Math.abs(diff) >= size) return RELATIVE.format(Math.trunc(diff / size), unit);
  }
  return "just now";
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}

const LANGUAGE_NAMES = new Intl.DisplayNames(["en"], { type: "language" });

// The languages Whisper reports most. Local Whisper sends codes such as "en",
// hosted Whisper sends English names such as "english".
const WHISPER_CODES =
  "en zh de es ru ko fr ja pt tr pl ca nl ar sv it id hi fi vi he uk el ms cs ro da hu ta no th ur hr bg lt cy sk te fa lv bn sr sl et mk is hy ne mn kk sq sw gl mr pa si km ka be tg gu am lo uz mt my tl mg as tt ln ha";

const CODE_BY_NAME = new Map(
  WHISPER_CODES.split(" ").map((code) => [LANGUAGE_NAMES.of(code)?.toLowerCase(), code]),
);

/** The language tag for a code or an English name, for a lang attribute. */
export function validLang(value: string | null): string | undefined {
  if (!value) return undefined;
  const named = CODE_BY_NAME.get(value.trim().toLowerCase());
  if (named) return named;
  if (!/^[a-z]{2,3}(-[A-Za-z0-9]+)*$/i.test(value)) return undefined;
  try {
    return Intl.getCanonicalLocales(value)[0];
  } catch {
    return undefined;
  }
}

/** "en" and "english" both become "English". Anything unknown is shown as sent. */
export function languageName(value: string | null): string | null {
  if (!value) return null;
  const tag = validLang(value);
  if (!tag) return value;
  try {
    return LANGUAGE_NAMES.of(tag) ?? value;
  } catch {
    return value;
  }
}
