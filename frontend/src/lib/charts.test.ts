import { describe, expect, it } from "vitest";

import { columnPath, monthLabel, monthTickIndexes, niceScale, share } from "./charts";

describe("niceScale", () => {
  it("rounds the maximum up to a round step", () => {
    expect(niceScale(437)).toEqual({ max: 600, ticks: [200, 400, 600] });
    expect(niceScale(3510)).toEqual({ max: 4000, ticks: [1000, 2000, 3000, 4000] });
    expect(niceScale(7)).toEqual({ max: 8, ticks: [2, 4, 6, 8] });
  });

  it("handles empty data", () => {
    expect(niceScale(0)).toEqual({ max: 1, ticks: [1] });
  });
});

describe("columnPath", () => {
  it("rounds only the top corners", () => {
    expect(columnPath(10, 100, 20, 50)).toBe("M10,100 V54 Q10,50 14,50 H26 Q30,50 30,54 V100 Z");
  });

  it("shrinks the radius for tiny columns and draws nothing for zero", () => {
    expect(columnPath(0, 10, 2, 1)).toBe("M0,10 V10 Q0,9 1,9 H1 Q2,9 2,10 V10 Z");
    expect(columnPath(0, 10, 20, 0)).toBe("");
  });
});

describe("month labels", () => {
  it("formats a month", () => {
    expect(monthLabel("2025-03")).toBe("Mar 2025");
  });

  it("labels every month when few, Januaries when many", () => {
    expect(monthTickIndexes(["2025-01", "2025-02", "2025-03"])).toEqual([0, 1, 2]);
    const months = Array.from({ length: 36 }, (_, i) => `${2023 + Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, "0")}`);
    expect(monthTickIndexes(months)).toEqual([0, 12, 24]);
  });

  it("falls back to every k-th month", () => {
    const months = Array.from({ length: 10 }, (_, i) => `2025-${String(i + 2).padStart(2, "0")}`);
    expect(monthTickIndexes(months, 5)).toEqual([0, 2, 4, 6, 8]);
  });
});

describe("share", () => {
  it("gives whole percentages", () => {
    expect(share(324, 5928)).toBe("5%");
    expect(share(3, 5928)).toBe("<1%");
    expect(share(0, 10)).toBe("0%");
    expect(share(5, 0)).toBe("0%");
  });
});
