import { describe, expect, it } from "vitest";

import { actionsFor, connectProblem, isActive } from "./publication";

describe("publication actions", () => {
  it("never offers to retry a post that may already be on LinkedIn", () => {
    expect(actionsFor({ status: "needs_check" })).toEqual(["check"]);
    expect(isActive({ status: "needs_check" })).toBe(true);
  });
  it("offers retry only after a failure, and nothing while sending", () => {
    expect(actionsFor({ status: "failed" })).toEqual(["retry"]);
    expect(actionsFor({ status: "publishing" })).toEqual([]);
    expect(isActive({ status: "failed" })).toBe(false);
  });
  it("explains why connecting didn't work", () => {
    expect(connectProblem("declined")).toMatch(/cancelled/);
    expect(connectProblem("anything else")).toMatch(/didn't accept/);
  });
});
