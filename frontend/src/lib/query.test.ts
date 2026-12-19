import { describe, expect, it } from "vitest";

import { EMPTY_FILTERS, filtersFromJob, formatBytes, isActive, resultParams, toggle, usesPeople } from "./query";

describe("resultParams", () => {
  it("leaves out empty filters", () => {
    expect(resultParams(EMPTY_FILTERS).toString()).toBe("");
  });

  it("repeats list values and keeps sort and paging", () => {
    const params = resultParams(
      { ...EMPTY_FILTERS, categories: ["founder", "hr_recruitment"], q: "  ada ", company: "", has_email: false, missing: ["company"] },
      { sort: "name", order: "desc" },
      { page: 2, page_size: 50, ignored: undefined },
    );
    expect(params.getAll("categories")).toEqual(["founder", "hr_recruitment"]);
    expect(params.get("q")).toBe("ada");
    expect(params.has("company")).toBe(false);
    expect(params.get("has_email")).toBe("false");
    expect(params.getAll("missing")).toEqual(["company"]);
    expect(params.get("sort")).toBe("name");
    expect(params.get("order")).toBe("desc");
    expect(params.get("page")).toBe("2");
    expect(params.has("ignored")).toBe(false);
  });

  it("sends seniority levels and the exact company", () => {
    const params = resultParams({ ...EMPTY_FILTERS, seniority: ["senior", "director"], company_is: "Acme & Co" });
    expect(params.getAll("seniority")).toEqual(["senior", "director"]);
    expect(params.get("company_is")).toBe("Acme & Co");
  });

  it("sends the saved-details filters", () => {
    const params = resultParams({ ...EMPTY_FILTERS, status: ["replied"], country: ["United Kingdom"], tags: ["AI"], follow_up_due: true, has_notes: false });
    expect(params.getAll("status")).toEqual(["replied"]);
    expect(params.getAll("country")).toEqual(["United Kingdom"]);
    expect(params.getAll("tags")).toEqual(["AI"]);
    expect(params.get("follow_up_due")).toBe("true");
    expect(params.get("has_notes")).toBe("false");
    expect(usesPeople(EMPTY_FILTERS)).toBe(false);
    expect(usesPeople({ ...EMPTY_FILTERS, has_notes: false })).toBe(true);
  });

  it("encodes text safely", () => {
    expect(resultParams({ ...EMPTY_FILTERS, q: "a&b=c" }).toString()).toBe("q=a%26b%3Dc");
  });
});

describe("helpers", () => {
  it("restores a job's saved filters", () => {
    expect(filtersFromJob({ categories: ["founder"] })).toEqual({
      categories: ["founder"], seniority: [], missing: [], q: undefined, company: undefined, company_is: undefined,
      connected_from: undefined, connected_to: undefined, has_email: undefined,
      status: [], country: [], tags: [], follow_up_due: undefined, has_notes: undefined,
    });
    expect(filtersFromJob(undefined).categories).toEqual([]);
  });

  it("knows which statuses still change", () => {
    expect(isActive("queued")).toBe(true);
    expect(isActive("processing")).toBe(true);
    expect(isActive("completed")).toBe(false);
    expect(isActive(null)).toBe(false);
  });

  it("toggles values and formats sizes", () => {
    expect(toggle(["a"], "b")).toEqual(["a", "b"]);
    expect(toggle(["a", "b"], "a")).toEqual(["b"]);
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(699682)).toBe("683.3 KB");
    expect(formatBytes(5 * 1024 * 1024)).toBe("5.0 MB");
  });
});
