import { describe, expect, it } from "vitest";

import { formatBytes, languageName, plural, relativeTime, sentence, truncateMiddle, validLang } from "./format";

describe("format helpers", () => {
  it("sizes files", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toBe("2 KB");
    expect(formatBytes(8.4 * 1024 * 1024)).toBe("8.4 MB");
    expect(formatBytes(120 * 1024 * 1024)).toBe("120 MB");
  });

  it("keeps both ends of a long name", () => {
    const name = "Quarterly planning with the whole team, final.m4a";
    const short = truncateMiddle(name, 20);
    expect(short).toHaveLength(20);
    expect(short.endsWith("al.m4a")).toBe(true);
    expect(truncateMiddle("short.mp3", 20)).toBe("short.mp3");
  });

  it("turns a server message into a sentence", () => {
    expect(sentence("the AI service is busy")).toBe("The AI service is busy.");
    expect(sentence("Done!")).toBe("Done!");
    expect(sentence("   ")).toBe("");
  });

  it("says how long ago", () => {
    const now = Date.UTC(2026, 11, 23, 12);
    expect(relativeTime(new Date(now - 30_000), now)).toBe("just now");
    expect(relativeTime(new Date(now - 2 * 3600_000), now)).toBe("2 hours ago");
    expect(relativeTime(new Date(now - 86400_000), now)).toBe("yesterday");
    expect(relativeTime(new Date(Number.NaN), now)).toBe("");
  });

  it("counts things", () => {
    expect(plural(1, "line")).toBe("1 line");
    expect(plural(3, "entry", "entries")).toBe("3 entries");
  });

  it("reads Whisper's language codes and names", () => {
    expect(validLang("english")).toBe("en");
    expect(validLang("de")).toBe("de");
    expect(validLang("not a language")).toBeUndefined();
    expect(languageName("en")).toBe("English");
    expect(languageName("klingonish")).toBe("klingonish");
    expect(languageName(null)).toBeNull();
  });
});
