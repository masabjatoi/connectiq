import { describe, expect, it } from "vitest";

import { activeNav, NAV, page } from "./pages";

describe("activeNav", () => {
  it("selects the page and its detail pages", () => {
    expect(activeNav("/")).toBe("/");
    expect(activeNav("/connections")).toBe("/connections");
    expect(activeNav("/connections/abc")).toBe("/connections");
    expect(activeNav("/companies/xyz")).toBe("/companies");
    expect(activeNav("/founders/xyz")).toBe("/founders");
  });

  it("selects nothing for a page outside the menu", () => {
    expect(activeNav("/search")).toBe("");
    expect(activeNav("/settings")).toBe("");
  });
});

describe("pages", () => {
  it("has ten menu items, each with a title and a description", () => {
    expect(NAV.map((n) => n.title)).toEqual([
      "Today",
      "Priorities",
      "Conversations",
      "People",
      "Companies",
      "Founders",
      "Opportunities",
      "Saved",
      "Content",
      "Insights",
    ]);
    for (const n of NAV) {
      expect(n.title.length).toBeGreaterThan(0);
      expect(page(n.path)?.description.length ?? 0).toBeGreaterThan(20);
    }
  });

  it("keeps the pages that became tabs registered, so their line still shows in the tab", () => {
    for (const path of ["/work", "/inbox", "/outreach-drafts", "/career", "/activity", "/settings"]) {
      expect(page(path).description.length).toBeGreaterThan(20);
    }
  });
});
