import { describe, expect, it } from "vitest";

import { apiBase } from "./api";

describe("the API address setting", () => {
  it("falls back to the local API when unset or blank", () => {
    expect(apiBase(undefined)).toBe("http://localhost:8000");
    expect(apiBase("")).toBe("http://localhost:8000");
    expect(apiBase("   ")).toBe("http://localhost:8000");
  });

  it("drops trailing slashes so paths never start with //", () => {
    expect(apiBase("https://api.example.com/")).toBe("https://api.example.com");
    expect(apiBase("https://api.example.com/v1//")).toBe("https://api.example.com/v1");
  });

  it("keeps a clean address as it is", () => {
    expect(apiBase("http://127.0.0.1:9000")).toBe("http://127.0.0.1:9000");
  });
});
