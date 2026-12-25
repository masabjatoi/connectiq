import type { EnrichmentStatus } from "../../api/types";

export type StepKey = "request" | "upload" | "places" | "companies" | "goal";
export const STEP_KEYS: StepKey[] = ["request", "upload", "places", "companies", "goal"];

export interface SetupFacts {
  people: number;
  coverage: Pick<EnrichmentStatus["coverage"], "contacts_looked_up" | "companies_researched"> | undefined;
  hasGoal: boolean;
}

/** Which steps the data itself shows are done. Nothing is ticked because a button was pressed. */
export function doneSteps({ people, coverage, hasGoal }: SetupFacts): Set<StepKey> {
  const done = new Set<StepKey>();
  if (people > 0) done.add("request").add("upload");
  if ((coverage?.contacts_looked_up ?? 0) > 0) done.add("places");
  if ((coverage?.companies_researched ?? 0) > 0) done.add("companies");
  if (people > 0 && hasGoal) done.add("goal");
  return done;
}

/** Everything after the upload needs people to work with. */
export function isLocked(step: StepKey, people: number): boolean {
  return people === 0 && step !== "request" && step !== "upload";
}

/** The step to show: the first one that is neither done nor passed over, or null when none is left. */
export function nextStep(done: Set<StepKey>, passed: Set<StepKey>, people: number): StepKey | null {
  return STEP_KEYS.find((k) => !done.has(k) && !passed.has(k) && !isLocked(k, people)) ?? null;
}
