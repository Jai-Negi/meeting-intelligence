import { describe, expect, it } from "vitest";

import { parseMeetingDetail } from "./parse";

const BASE = { job_id: "job-1", status: "completed", text: "We ship on Friday.", segments: [], action_items: [], decisions: [], timeline: [], flags: [] };

describe("reading a meeting's detail", () => {
  it("takes the name and upload time the server sends with it", () => {
    const detail = parseMeetingDetail({ ...BASE, filename: "Weekly sync.mp3", created_at: "2026-12-23T01:30:00" });
    expect(detail?.filename).toBe("Weekly sync.mp3");
    expect(detail?.created_at).toBe("2026-12-23T01:30:00");
  });

  it("still reads a detail without them, as an older server sends", () => {
    const detail = parseMeetingDetail(BASE);
    expect(detail?.filename).toBeUndefined();
    expect(detail?.created_at).toBeUndefined();
  });

  it("refuses something that is not a meeting", () => {
    expect(parseMeetingDetail({ status: "completed" })).toBeNull();
    expect(parseMeetingDetail({ ...BASE, status: "exploded" })).toBeNull();
    expect(parseMeetingDetail(null)).toBeNull();
  });

  it("counts entries it could not read instead of failing", () => {
    const detail = parseMeetingDetail({ ...BASE, action_items: [{ description: "Send the deck" }, { nonsense: 1 }] });
    expect(detail?.action_items).toHaveLength(1);
    expect(detail?.unreadable).toBe(1);
  });
});
