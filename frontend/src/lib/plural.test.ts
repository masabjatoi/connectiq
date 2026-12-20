import { describe, expect, it } from "vitest";

import { count } from "./plural";

describe("count", () => {
  it("uses the singular for one and the plural otherwise", () => {
    expect(count(1, "person", "people")).toBe("1 person");
    expect(count(0, "person", "people")).toBe("0 people");
    expect(count(1204, "company", "companies")).toBe(`${(1204).toLocaleString()} companies`);
    expect(count(2, "entry", "entries")).toBe("2 entries");
    expect(count(1, "reply")).toBe("1 reply");
  });
});
