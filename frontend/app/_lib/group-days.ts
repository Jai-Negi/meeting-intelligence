import { parseUtc } from "./time";
import type { MeetingListItem } from "./types";

export type DayGroup = { label: "Today" | "Yesterday" | "Earlier"; items: MeetingListItem[] };

function dayStart(d: Date): number {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
}

/** Today, Yesterday and Earlier in the viewer's time zone. Order inside each group is kept. */
export function groupByDay(list: MeetingListItem[], now = new Date()): DayGroup[] {
  const today = dayStart(now);
  const day = 86400000;
  const groups: DayGroup[] = [
    { label: "Today", items: [] },
    { label: "Yesterday", items: [] },
    { label: "Earlier", items: [] },
  ];
  for (const m of list) {
    const when = parseUtc(m.created_at);
    const start = Number.isNaN(when.getTime()) ? 0 : dayStart(when);
    groups[start >= today ? 0 : start >= today - day ? 1 : 2].items.push(m);
  }
  return groups.filter((g) => g.items.length > 0);
}
