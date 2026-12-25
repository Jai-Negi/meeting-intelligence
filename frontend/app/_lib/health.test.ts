import { describe, expect, it } from "vitest";

import { allowedExtensions, formatList, isAllowedFile, isOverLimit, limitText, providerNote } from "./health";

const MB = 1024 * 1024;

describe("the upload size check", () => {
  it("counts a megabyte the way the server does", () => {
    expect(isOverLimit(25 * MB, 25)).toBe(false);
    expect(isOverLimit(25 * MB + 1, 25)).toBe(true);
  });

  it("never blocks when the server's limit is unknown", () => {
    expect(isOverLimit(10_000 * MB, null)).toBe(false);
  });

  it("shows the limit only when it is known", () => {
    expect(limitText(25)).toBe("Up to 25 MB per recording.");
    expect(limitText(null)).toBeNull();
  });
});

describe("accepted file types", () => {
  it("refuses aac for Groq, which does not take it", () => {
    expect(allowedExtensions("groq")).not.toContain(".aac");
    expect(allowedExtensions("local")).toContain(".aac");
    expect(allowedExtensions(null)).toContain(".aac");
  });

  it("checks the extension without caring about case", () => {
    expect(isAllowedFile("Standup.MP3", "groq")).toBe(true);
    expect(isAllowedFile("notes.txt", "groq")).toBe(false);
    expect(isAllowedFile("no-extension", "local")).toBe(false);
  });

  it("lists types for a message", () => {
    expect(formatList([".mp3", ".m4a", ".wav"])).toBe("mp3, m4a or wav");
    expect(formatList([".mp3"])).toBe("mp3");
    expect(formatList([])).toBe("");
  });

  it("names who transcribes", () => {
    expect(providerNote("groq")).toBe("Transcribed by: Groq");
    expect(providerNote("local")).toBe("Transcribed on the server");
    expect(providerNote(null)).toBeNull();
  });
});
