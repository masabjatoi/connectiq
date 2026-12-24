import { describe, expect, it } from "vitest";

import { linkify } from "./linkify";

describe("linkify", () => {
  it("makes web links clickable and leaves the sentence's punctuation out", () => {
    expect(linkify("Apply: https://example.com/a?b=1. Thanks")).toEqual([
      { text: "Apply: " },
      { text: "https://example.com/a?b=1", href: "https://example.com/a?b=1" },
      { text: ". Thanks" },
    ]);
  });

  it("never links anything but http and https", () => {
    expect(linkify("javascript:alert(1) and mail me")).toEqual([{ text: "javascript:alert(1) and mail me" }]);
    expect(linkify("")).toEqual([]);
  });
});
