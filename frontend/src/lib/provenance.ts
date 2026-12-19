// How provenance is shown: one label and colour per field state, one label per source.

import type { FieldName, FieldState } from "../api/types";

export const FIELD_LABEL: Record<FieldName, string> = {
  position: "Position",
  company: "Company",
  email: "Email",
  country: "Country",
  city: "City",
};

export const STATE_LABEL: Record<FieldState, string> = {
  manually_verified: "Verified by you",
  verified: "Verified",
  unverified: "Unverified",
  inferred: "Inferred",
  unknown: "Unknown",
  conflicting: "Conflicting",
};

export const STATE_COLOR: Record<FieldState, string> = {
  manually_verified: "green",
  verified: "cyan",
  unverified: "default",
  inferred: "gold",
  unknown: "default",
  conflicting: "red",
};

export const STATE_HELP: Record<FieldState, string> = {
  manually_verified: "You entered or confirmed this value. Imports and guesses never replace it.",
  verified: "Confirmed by a source.",
  unverified: "From an import or a source that has not been confirmed.",
  inferred: "A guess from rules or a model. Not a fact.",
  unknown: "No source says anything about this yet.",
  conflicting: "A newer source disagrees with the value shown. Choose which one is right.",
};

const SOURCE_LABEL: Record<string, string> = {
  import: "LinkedIn export",
  user_file: "Your details file",
  manual: "You",
  inference: "Rules",
  research: "Research",
  llm: "AI model",
  provider: "Data provider",
  archive: "LinkedIn archive",
};

export function sourceLabel(source: string | null | undefined): string {
  if (!source) return "No source";
  return SOURCE_LABEL[source] ?? source;
}

export function stateOf(status: Partial<Record<FieldName, FieldState>>, field: FieldName): FieldState {
  return status[field] ?? "unknown";
}
