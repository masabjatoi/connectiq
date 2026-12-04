// Shapes returned by the ConnectIQ API (backend/app/modules/*/schemas.py).

export interface User {
  id: string;
  email: string;
}

export interface ColumnMatch {
  field: string;
  label: string;
  column: string;
}

export type JobStatus = "queued" | "processing" | "completed" | "failed";

export interface Upload {
  id: string;
  filename: string;
  size_bytes: number;
  data_rows: number;
  encoding: string;
  delimiter: string;
  matched_columns: ColumnMatch[];
  unknown_columns: string[];
  warnings: string[];
  created_at: string;
  job_id: string | null;
  job_status: JobStatus | null;
  duplicate: boolean;
}

export interface CategoryCount {
  key: string;
  label: string;
  count: number;
}

export interface Job {
  id: string;
  upload_id: string;
  status: JobStatus;
  progress: number;
  filters: Partial<ResultFilters>;
  attempts: number;
  total_rows: number;
  processed_rows: number;
  valid_rows: number;
  skipped_rows: number;
  duplicate_rows: number;
  warning_rows: number;
  category_counts: CategoryCount[];
  with_email: number;
  missing_company: number;
  missing_position: number;
  rules_version: string | null;
  /** False while results are being re-classified with the latest rules. */
  rules_current: boolean;
  error_code: string | null;
  error_message: string | null;
  retryable: boolean;
  queued_at: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface Connection {
  id: string;
  row_number: number;
  first_name: string | null;
  last_name: string | null;
  full_name: string | null;
  profile_url: string | null;
  email: string | null;
  company: string | null;
  position: string | null;
  connected_on: string | null;
  categories: string[];
  auto_categories: string[];
  categories_overridden: boolean;
  seniority: string;
}

export interface RowIssue {
  row_number: number;
  severity: "skipped" | "duplicate" | "warning";
  code: string;
  field: string | null;
  duplicate_of_row: number | null;
  message: string;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface Category {
  key: string;
  label: string;
  /** One of the user's own categories. */
  custom?: boolean;
}

export type MissingField = "company" | "position" | "email" | "profile_url";

export interface ResultFilters {
  categories: string[];
  q?: string;
  company?: string;
  /** Exactly this company (case-insensitive), chosen in the Companies tab. */
  company_is?: string;
  seniority: string[];
  connected_from?: string;
  connected_to?: string;
  has_email?: boolean;
  missing: MissingField[];
}

export interface SortState {
  sort?: "name" | "company" | "position" | "connected_on" | "row_number";
  order?: "asc" | "desc";
}

export interface TitleCount {
  title: string;
  count: number;
  fixed: number;
}

export interface UnmatchedTitles {
  connections: number;
  titles: number;
  items: TitleCount[];
}

export interface ComparedFile {
  job_id: string;
  upload_id: string;
  filename: string;
  uploaded_at: string;
  connections: number;
}

export interface Changes {
  base: ComparedFile | null;
  added: number;
  removed: number;
  in_both: number;
  without_url: number;
}

export type ChangeKind = "added" | "removed";

export interface Company {
  key: string;
  name: string;
  count: number;
  categories: Record<string, number>;
  seniority: Record<string, number>;
}

export interface MonthCount {
  month: string;
  count: number;
}

export interface LevelCount {
  key: string;
  label: string;
  count: number;
}

export interface Stats {
  by_month: MonthCount[];
  by_seniority: LevelCount[];
  with_date: number;
  without_date: number;
}

export type RuleKind = "category" | "seniority";
export type MatchType = "contains" | "exact";

export interface RuleInput {
  kind: RuleKind;
  match: MatchType;
  phrase: string;
  add_categories: string[];
  remove_categories: string[];
  level: string | null;
}

export interface Rule extends RuleInput {
  id: string;
  created_at: string;
}

export interface Classified {
  categories: string[];
  seniority: string;
}

export interface Preview {
  builtin: Classified;
  current: Classified;
  matched_rule_ids: string[];
  with_draft: Classified | null;
  draft_matches_title: boolean | null;
  draft_matches_in_job: number | null;
}

export interface BuiltinRules {
  version: string;
  categories: { key: string; label: string; phrases: string[]; only_at_start: string[]; not_when: string[] }[];
  seniority: { key: string; label: string; phrases: string[]; not_when: string[] }[];
  abbreviations: Record<string, string>;
}

export interface AssistStatus {
  chat: boolean;
  research: boolean;
  provider: string | null;
  model: string | null;
}

export interface ChatStep {
  tool: string;
  arguments: Record<string, unknown>;
  summary: string;
}

export interface ChatPerson {
  id: string;
  name: string | null;
  position: string | null;
  company: string | null;
  categories: string[];
  seniority: string;
  connected_on: string | null;
  profile_url: string | null;
}

export interface ChatReply {
  reply: string;
  steps: ChatStep[];
  people: ChatPerson[];
}

export interface ResearchReply {
  person: ChatPerson;
  queries: string[];
  summary: string;
  /** Pages checked to be about this person (name and company) or about their company; the summary cites them. */
  sources: { number: number; title: string; url: string; about: "person" | "company" }[];
  /** Never summarized: pages naming someone with the same name but not the company ("person"), and pages about
   * a company with the same name that nothing links to this person ("company"). */
  possible: { title: string; url: string; about: "person" | "company" }[];
}
