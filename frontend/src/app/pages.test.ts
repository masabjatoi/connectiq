import { describe, expect, it } from "vitest";

import { activeNav, NAV, page } from "./pages";

describe("activeNav", () => {
  it("selects the page and its detail pages", () => {
    expect(activeNav("/")).toBe("/");
    expect(activeNav("/connections")).toBe("/connections");
    expect(activeNav("/connections/abc")).toBe("/connections");
    expect(activeNav("/companies/xyz")).toBe("/companies");
  });

  it("selects nothing for a page outside the menu", () => {
    expect(activeNav("/search")).toBe("");
  });
});

describe("pages", () => {
  it("gives every page in the menu a title and a description", () => {
    for (const n of NAV) {
      expect(n.title.length).toBeGreaterThan(0);
      expect(page(n.path)?.description.length ?? 0).toBeGreaterThan(20);
    }
  });
});
