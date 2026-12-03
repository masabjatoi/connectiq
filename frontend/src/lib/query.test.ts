import { describe, expect, it } from "vitest";

import { EMPTY_FILTERS, filtersFromJob, formatBytes, isActive, resultParams, toggle } from "./query";

describe("resultParams", () => {
  it("leaves out empty filters", () => {
    expect(resultParams(EMPTY_FILTERS).toString()).toBe("");
  });

  it("repeats list values and keeps sort and paging", () => {
    const params = resultParams(
      { categories: ["founder", "hr_recruitment"], seniority: [], q: "  ada ", company: "", has_email: false, missing: ["company"] },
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

  it("encodes text safely", () => {
    expect(resultParams({ ...EMPTY_FILTERS, q: "a&b=c" }).toString()).toBe("q=a%26b%3Dc");
  });
});

describe("helpers", () => {
  it("restores a job's saved filters", () => {
    expect(filtersFromJob({ categories: ["founder"] })).toEqual({
      categories: ["founder"], seniority: [], missing: [], q: undefined, company: undefined, company_is: undefined,
      connected_from: undefined, connected_to: undefined, has_email: undefined,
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
