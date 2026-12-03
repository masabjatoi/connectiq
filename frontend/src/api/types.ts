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
