import type {
  ActionItem,
  Decision,
  EmailDraft,
  Flag,
  FlagKind,
  JobStatus,
  MeetingDetail,
  MeetingList,
  MeetingListItem,
  ListStatus,
  Segment,
  Summary,
  TimelineEvent,
  UploadResult,
} from "./types";

// Small guards for what the backend sends. Anything that does not fit is
// dropped or turned into a safe default, never trusted blindly.

type Obj = Record<string, unknown>;

const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const str = (v: unknown): string | null => (typeof v === "string" ? v : null);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const list = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

const STATUSES: JobStatus[] = ["processing", "completed", "failed"];
const KINDS: FlagKind[] = ["meeting", "action_item", "decision", "summary"];

function status(v: unknown): JobStatus | null {
  return STATUSES.find((s) => s === v) ?? null;
}

function segment(v: unknown): Segment | null {
  if (!isObj(v)) return null;
  const text = str(v.text);
  const start = num(v.start);
  if (text === null || start === null) return null;
  return { start, end: num(v.end) ?? start, text };
}

function actionItem(v: unknown, at: number): ActionItem | null {
  if (!isObj(v) || str(v.description) === null) return null;
  return { at, description: String(v.description), owner: str(v.owner), due_date: str(v.due_date) };
}

function decision(v: unknown, at: number): Decision | null {
  if (!isObj(v) || str(v.decision) === null) return null;
  return { at, decision: String(v.decision), context: str(v.context) };
}

function timelineEvent(v: unknown): TimelineEvent | null {
  if (!isObj(v) || str(v.topic) === null) return null;
  return { topic: String(v.topic), summary: str(v.summary) ?? "", approx_time: str(v.approx_time) };
}

function summary(v: unknown): Summary | null {
  if (!isObj(v) || str(v.overview) === null) return null;
  return { overview: String(v.overview), key_points: list(v.key_points).filter((k): k is string => typeof k === "string") };
}

// A flag is never dropped. An unknown kind is shown as a note about the whole
// meeting, and an unusable index sends it to "other flags".
function flag(v: unknown): Flag | null {
  if (!isObj(v)) return null;
  const kind = KINDS.find((k) => k === v.kind) ?? "meeting";
  const index = num(v.item_index);
  return {
    kind,
    code: str(v.code) ?? "unknown",
    item_index: index !== null && Number.isInteger(index) && index >= 0 ? index : null,
    detail: str(v.detail) ?? "",
  };
}

/** Rows that fit are kept. Rows that do not are counted, so the page can say so. */
function many<T>(v: unknown, one: (x: unknown, at: number) => T | null, bad: Bad, key: keyof NonNullable<MeetingDetail["unreadableBy"]>): T[] {
  const rows = list(v);
  const good = rows.map(one).filter((x): x is T => x !== null);
  const lost = rows.length - good.length;
  bad.count += lost;
  if (lost > 0) bad.by[key] = (bad.by[key] ?? 0) + lost;
  return good;
}

type Bad = { count: number; by: NonNullable<MeetingDetail["unreadableBy"]> };

/** Absent is fine (empty). Present but not a list means the answer cannot be trusted. */
const listOrAbsent = (v: unknown): boolean => v === undefined || v === null || Array.isArray(v);

/** Every row is kept, even with a status this page does not know. Only rows with no id are lost, and counted. */
export function parseMeetingList(v: unknown): MeetingList | null {
  if (!Array.isArray(v)) return null;
  let unreadable = 0;
  const items = v.flatMap((row): MeetingListItem[] => {
    const id = isObj(row) ? str(row.job_id) : null;
    if (!isObj(row) || id === null) {
      unreadable += 1;
      return [];
    }
    const st = status(row.status);
    const shown: ListStatus = st ?? "other";
    return [
      {
        job_id: id,
        filename: str(row.filename) ?? "Meeting",
        status: shown,
        ...(st === null ? { statusText: typeof row.status === "string" && row.status ? row.status : "Unknown status" } : {}),
        created_at: str(row.created_at) ?? "",
      },
    ];
  });
  return { items, unreadable };
}

export function parseMeetingDetail(v: unknown): MeetingDetail | null {
  if (!isObj(v)) return null;
  const st = status(v.status);
  const id = str(v.job_id);
  if (st === null || id === null) return null;
  const lists = [v.segments, v.action_items, v.decisions, v.timeline, v.flags];
  if (!lists.every(listOrAbsent) || (v.summary !== undefined && v.summary !== null && !isObj(v.summary))) return null;
  const bad: Bad = { count: 0, by: {} };
  const parsedSummary = summary(v.summary);
  if (v.summary && !parsedSummary) {
    bad.count += 1;
    bad.by.summary = 1;
  }
  return {
    job_id: id,
    status: st,
    text: str(v.text),
    language: str(v.language),
    segments: many(v.segments, segment, bad, "segments"),
    summary: parsedSummary,
    action_items: many(v.action_items, actionItem, bad, "action_items"),
    timeline: many(v.timeline, timelineEvent, bad, "timeline"),
    decisions: many(v.decisions, decision, bad, "decisions"),
    error: str(v.error),
    flags: many(v.flags, flag, bad, "flags"),
    filename: str(v.filename) ?? undefined,
    created_at: str(v.created_at) ?? undefined,
    unreadable: bad.count,
    unreadableBy: bad.by,
  };
}

export function parseUploadResult(v: unknown): UploadResult | null {
  if (!isObj(v)) return null;
  const id = str(v.job_id);
  const st = status(v.status);
  return id === null ? null : { job_id: id, filename: str(v.filename) ?? "", status: st ?? "processing" };
}

export function parseEmailDraft(v: unknown): EmailDraft | null {
  if (!isObj(v)) return null;
  const subject = str(v.subject);
  const body = str(v.body);
  return subject === null || body === null ? null : { subject, body };
}
