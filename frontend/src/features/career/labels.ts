import type { CareerOptions } from "../../api/types";

export const OPPORTUNITY_COLOR: Record<string, string> = {
  saved: "default",
  interested: "blue",
  preparing: "gold",
  applied: "processing",
  interviewing: "cyan",
  offer: "green",
  accepted: "green",
  rejected: "default",
  withdrawn: "default",
  archived: "default",
};

export const ARRANGEMENT_LABEL: Record<string, string> = {
  remote: "Remote",
  hybrid: "Hybrid",
  onsite: "On-site",
  unknown: "Not known",
};

export const OUTCOME_LABEL: Record<string, string> = {
  scheduled: "Scheduled",
  waiting: "Waiting to hear",
  passed: "Passed",
  failed: "Not passed",
  cancelled: "Cancelled",
};

export const SOURCE_LABEL: Record<string, string> = {
  manual: "Added by you",
  linkedin_archive: "LinkedIn archive",
  research: "Research",
};

export function labelOf(list: CareerOptions["kinds"] | undefined, key: string | null | undefined): string {
  if (!key) return "–";
  return list?.find((o) => o.key === key)?.label ?? key;
}
