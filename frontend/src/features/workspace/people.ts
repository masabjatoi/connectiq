import type { PersonStatus } from "../../api/types";

/** Tag colours for the outreach statuses. */
export const STATUS_COLORS: Record<PersonStatus, string | undefined> = {
  not_contacted: undefined,
  to_contact: "gold",
  contacted: "blue",
  replied: "green",
  in_conversation: "purple",
  not_interested: "default",
  do_not_contact: "red",
};

/** "2026-12-24" is today or earlier. Dates are calendar days, compared as text in ISO form. */
export function isDue(date: string | null | undefined, today: string): boolean {
  return Boolean(date) && (date as string) <= today;
}

/** Plain messages for the import's problem codes. */
export const IMPORT_PROBLEMS: Record<string, string> = {
  "row.no_profile_url": "rows had no profile URL and were skipped",
  "row.invalid_profile_url": "rows had a URL that isn't a LinkedIn profile and were skipped",
  "row.nothing_to_import": "rows had nothing to save besides the profile URL, so no record was made",
  "row.repeated_person": "rows repeated a person from an earlier row and were combined with it",
  "field.unknown_status": "status values weren't recognised and were left as they were",
  "field.invalid_score": "scores weren't a number from 0 to 100 and were left as they were",
  "field.invalid_date": "dates couldn't be read and were left as they were",
};
