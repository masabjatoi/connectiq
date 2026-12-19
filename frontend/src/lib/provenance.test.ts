import { describe, expect, it } from "vitest";

import { contactParams } from "../api/client";
import { sourceLabel, stateOf, STATE_LABEL } from "./provenance";

describe("provenance", () => {
  it("labels every field state", () => {
    expect(Object.keys(STATE_LABEL).sort()).toEqual(
      ["conflicting", "inferred", "manually_verified", "unknown", "unverified", "verified"],
    );
  });

  it("treats a missing state as unknown", () => {
    expect(stateOf({}, "country")).toBe("unknown");
    expect(stateOf({ country: "inferred" }, "country")).toBe("inferred");
  });

  it("names sources in plain words and never hides an unexpected one", () => {
    expect(sourceLabel("import")).toBe("LinkedIn export");
    expect(sourceLabel("manual")).toBe("You");
    expect(sourceLabel(null)).toBe("No source");
    expect(sourceLabel("something_new")).toBe("something_new");
  });
});

describe("contactParams", () => {
  it("repeats list keys and drops empty values", () => {
    const params = contactParams({ q: "", categories: ["founder", "hr_recruitment"], missing: [], has_email: false, page: 2 });
    expect(params.toString()).toBe("categories=founder&categories=hr_recruitment&has_email=false&page=2");
  });
});
