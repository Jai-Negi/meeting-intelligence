// Shapes the backend returns. Kept in one place so the app and the sample
// meeting agree with each other.

export type Segment = { start: number; end: number; text: string };

export type ActionItem = {
  /** Where this row was in the server's list. Flags refer to that position, even if earlier rows were dropped. */
  at?: number;
  description: string;
  owner: string | null;
  due_date: string | null;
};

export type Decision = { at?: number; decision: string; context: string | null };

export type TimelineEvent = {
  topic: string;
  summary: string;
  approx_time: string | null;
};

export type Summary = { overview: string; key_points: string[] };

export type JobStatus = "processing" | "completed" | "failed";

export type FlagKind = "meeting" | "action_item" | "decision" | "summary";

export type Flag = {
  kind: FlagKind;
  item_index: number | null;
  code: string;
  detail: string;
};

export type MeetingDetail = {
  job_id: string;
  status: JobStatus;
  text: string | null;
  language: string | null;
  segments: Segment[];
  summary: Summary | null;
  action_items: ActionItem[];
  timeline: TimelineEvent[];
  decisions: Decision[];
  error: string | null;
  flags: Flag[];
  /** The uploaded file's name and when it was uploaded. Absent from the sample. */
  filename?: string;
  created_at?: string;
  /** Rows in the answer that could not be read and were left out. */
  unreadable?: number;
  /** The same count by part of the answer, for the sections that came up empty. */
  unreadableBy?: Partial<Record<"action_items" | "decisions" | "timeline" | "summary" | "segments" | "flags", number>>;
};

export type ListStatus = JobStatus | "other";

export type MeetingListItem = {
  job_id: string;
  filename: string;
  /** "other" is a status this page does not know. It is kept, with its own words in statusText. */
  status: ListStatus;
  statusText?: string;
  created_at: string;
};

export type MeetingList = { items: MeetingListItem[]; unreadable: number };

export type UploadResult = { job_id: string; filename: string; status: JobStatus };

export type EmailDraft = { subject: string; body: string };

export type TranscriptionProvider = "groq" | "local";

export type Health = {
  status: string;
  transcription_provider: TranscriptionProvider | null;
  /** The largest recording the server accepts, in MB. Null when the server does not say. */
  max_upload_mb: number | null;
};

/** One mark in a passage of transcript text: the words and what they became. */
export type MarkKind = "action" | "decision" | "unsaid";
