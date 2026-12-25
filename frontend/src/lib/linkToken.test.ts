import { describe, expect, it } from "vitest";

import { tokenFromHash } from "./linkToken";

describe("tokenFromHash", () => {
  it("reads the token of an emailed link", () => {
    expect(tokenFromHash("#token=abc_DEF-1234567890")).toBe("abc_DEF-1234567890");
  });

  it("finds nothing in an incomplete link", () => {
    for (const hash of ["", "#", "#token=", "#token=short", "#other=abcdefghijkl", "#token=has spaces in it"]) expect(tokenFromHash(hash)).toBeNull();
  });
});
