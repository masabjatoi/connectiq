import { describe, expect, it } from "vitest";

import { localDate } from "./dates";

describe("localDate", () => {
  it("uses the local calendar day, zero-padded", () => {
    expect(localDate(new Date(2026, 0, 5, 23, 59))).toBe("2026-01-05");
    expect(localDate(new Date(2026, 11, 19, 0, 1))).toBe("2026-12-19");
  });
});
