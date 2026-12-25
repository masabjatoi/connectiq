import { describe, expect, it } from "vitest";

import { doneSteps, isLocked, nextStep, type StepKey } from "./progress";

const none = { contacts_looked_up: 0, companies_researched: 0 };
const passed = (...keys: StepKey[]) => new Set<StepKey>(keys);

describe("setup progress", () => {
  it("starts with asking LinkedIn for the file, and locks what needs people", () => {
    const done = doneSteps({ people: 0, coverage: none, hasGoal: false });
    expect(done.size).toBe(0);
    expect(nextStep(done, passed(), 0)).toBe("request");
    expect(nextStep(done, passed("request"), 0)).toBe("upload");
    expect(isLocked("places", 0)).toBe(true);
    expect(isLocked("places", 5)).toBe(false);
  });

  it("stays on the upload until people are in, even if it was passed over", () => {
    expect(nextStep(doneSteps({ people: 0, coverage: none, hasGoal: true }), passed("request", "upload"), 0)).toBeNull();
  });

  it("moves on by itself once the data shows a step is done", () => {
    const done = doneSteps({ people: 12, coverage: none, hasGoal: false });
    expect(nextStep(done, passed(), 12)).toBe("places");
    expect(nextStep(done, passed("places", "companies"), 12)).toBe("goal");
  });

  it("is finished when every step is done", () => {
    const done = doneSteps({ people: 12, coverage: { contacts_looked_up: 3, companies_researched: 2 }, hasGoal: true });
    expect(done.size).toBe(5);
    expect(nextStep(done, passed(), 12)).toBeNull();
  });

  it("works before the coverage has loaded", () => {
    expect(doneSteps({ people: 1, coverage: undefined, hasGoal: false }).has("places")).toBe(false);
  });
});
