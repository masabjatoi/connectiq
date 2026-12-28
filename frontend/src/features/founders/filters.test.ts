import { describe, expect, it } from "vitest";

import { activeFilters, directoryLink, directoryQuery, withFilter } from "./filters";

describe("founder directory filters", () => {
  it("lists only people you haven't written to until you choose otherwise", () => {
    expect(directoryQuery(new URLSearchParams("tab=directory"))).toEqual({ reached: "false" });
    expect(directoryQuery(new URLSearchParams("reached=true"))).toEqual({ reached: "true" });
    expect(directoryQuery(new URLSearchParams("reached=any&segment=england&bogus=1"))).toEqual({ segment: "england" });
  });

  it("opens exactly the people a number counts", () => {
    const link = new URL(directoryLink({ segment: "pakistan" }), "http://x");
    expect(link.pathname).toBe("/founders");
    expect(directoryQuery(link.searchParams)).toEqual({ segment: "pakistan" });
  });

  it("changing a filter goes back to the first page and keeps the rest", () => {
    const next = withFilter(new URLSearchParams("tab=directory&page=4&tier=1"), "city", "Lahore");
    expect(next.toString()).toBe("tab=directory&tier=1&city=Lahore");
    expect(withFilter(next, "tier", undefined).get("tier")).toBeNull();
    expect(activeFilters(next)).toBe(2);
  });
});
