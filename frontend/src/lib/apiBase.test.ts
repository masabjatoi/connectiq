import { describe, expect, it } from "vitest";

import { apiBase } from "./apiBase";

describe("apiBase", () => {
  it("uses the app's own address by default", () => {
    expect(apiBase(undefined)).toBe("/api/v1");
    expect(apiBase("  ")).toBe("/api/v1");
  });
  it("accepts another server, with or without a slash at the end", () => {
    expect(apiBase("https://api.example.com")).toBe("https://api.example.com/api/v1");
    expect(apiBase("https://api.example.com/")).toBe("https://api.example.com/api/v1");
  });
});
