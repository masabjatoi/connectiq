import { describe, expect, it } from "vitest";

import { localDate, showDate, showDateTime } from "./dates";

describe("localDate", () => {
  it("uses the local calendar day, zero-padded", () => {
    expect(localDate(new Date(2026, 0, 5, 23, 59))).toBe("2026-01-05");
    expect(localDate(new Date(2026, 11, 19, 0, 1))).toBe("2026-12-19");
  });
});

describe("showDate", () => {
  it("shows one format whatever the locale", () => {
    expect(showDate(new Date(2026, 11, 20, 9, 30))).toBe("20 Dec 2026");
    expect(showDate(new Date(2026, 0, 5))).toBe("5 Jan 2026");
  });

  it("reads a date-only value as that calendar day, not UTC midnight", () => {
    expect(showDate("2026-12-01")).toBe("1 Dec 2026");
    expect(showDate("2026-01-31")).toBe("31 Jan 2026");
  });

  it("is empty for a missing or unreadable value", () => {
    expect(showDate(null)).toBe("");
    expect(showDate(undefined)).toBe("");
    expect(showDate("")).toBe("");
    expect(showDate("not a date")).toBe("");
  });
});

describe("showDateTime", () => {
  it("adds a 24-hour time", () => {
    expect(showDateTime(new Date(2026, 11, 20, 14, 5))).toBe("20 Dec 2026, 14:05");
    expect(showDateTime(new Date(2026, 11, 20, 0, 0))).toBe("20 Dec 2026, 00:00");
    expect(showDateTime(null)).toBe("");
  });
});
