import { describe, expect, it } from "vitest";

import { isFormatRefusal } from "./upload-store";

describe("when to show the accepted formats after a refusal", () => {
  it("shows them for a file type refusal", () => {
    expect(isFormatRefusal(400, "unsupported file type '.txt'. Allowed types: .mp3, .wav")).toBe(true);
    expect(isFormatRefusal(415, "anything")).toBe(true);
  });

  it("does not show them for size, empty file or name refusals", () => {
    expect(isFormatRefusal(400, "file is 600.0MB, which exceeds the 500MB limit")).toBe(false);
    expect(isFormatRefusal(400, "file exceeds the 500MB limit")).toBe(false);
    expect(isFormatRefusal(400, "the uploaded file is empty")).toBe(false);
    expect(isFormatRefusal(400, "the file name is too long, rename the file to something shorter")).toBe(false);
  });

  it("does not show them for other errors", () => {
    expect(isFormatRefusal(500, "unsupported file type")).toBe(false);
  });
});
