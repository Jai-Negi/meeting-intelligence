import { defineConfig } from "vitest/config";

// Unit tests for the pure helpers in app/_lib. They run in Node: nothing here needs a browser.
export default defineConfig({
  test: {
    include: ["app/**/*.test.ts"],
    environment: "node",
  },
});
