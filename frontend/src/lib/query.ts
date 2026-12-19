import type { JobStatus, MissingField, PersonStatus, ResultFilters, SortState } from "../api/types";

export const EMPTY_FILTERS: ResultFilters = { categories: [], seniority: [], missing: [], status: [], country: [], tags: [] };

/** Query parameters for the results list and the CSV export. Empty values are left out. */
export function resultParams(f: ResultFilters, sort: SortState = {}, extra: Record<string, string | number | undefined> = {}): URLSearchParams {
  const params = new URLSearchParams();
  for (const c of f.categories) params.append("categories", c);
  if (f.q?.trim()) params.set("q", f.q.trim());
  if (f.company?.trim()) params.set("company", f.company.trim());
  if (f.company_is) params.set("company_is", f.company_is);
  for (const s of f.seniority) params.append("seniority", s);
  if (f.connected_from) params.set("connected_from", f.connected_from);
  if (f.connected_to) params.set("connected_to", f.connected_to);
  if (f.has_email !== undefined) params.set("has_email", String(f.has_email));
  for (const m of f.missing) params.append("missing", m);
  for (const s of f.status ?? []) params.append("status", s);
  for (const c of f.country ?? []) params.append("country", c);
  for (const t of f.tags ?? []) params.append("tags", t);
  if (f.follow_up_due !== undefined) params.set("follow_up_due", String(f.follow_up_due));
  if (f.has_notes !== undefined) params.set("has_notes", String(f.has_notes));
  if (sort.sort) {
    params.set("sort", sort.sort);
    params.set("order", sort.order ?? "asc");
  }
  for (const [key, value] of Object.entries(extra)) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  return params;
}

/** The filters a job was started with, completed with defaults. */
export function filtersFromJob(saved: Partial<ResultFilters> | undefined): ResultFilters {
  return {
    categories: Array.isArray(saved?.categories) ? [...saved.categories] : [],
    q: saved?.q,
    company: saved?.company,
    company_is: saved?.company_is,
    seniority: Array.isArray(saved?.seniority) ? [...saved.seniority] : [],
    connected_from: saved?.connected_from,
    connected_to: saved?.connected_to,
    has_email: saved?.has_email,
    missing: Array.isArray(saved?.missing) ? ([...saved.missing] as MissingField[]) : [],
    status: Array.isArray(saved?.status) ? ([...saved.status] as PersonStatus[]) : [],
    country: Array.isArray(saved?.country) ? [...saved.country] : [],
    tags: Array.isArray(saved?.tags) ? [...saved.tags] : [],
    follow_up_due: saved?.follow_up_due,
    has_notes: saved?.has_notes,
  };
}

/** True when any saved-details filter is set. */
export function usesPeople(f: ResultFilters): boolean {
  return Boolean(f.status?.length || f.country?.length || f.tags?.length || f.follow_up_due !== undefined || f.has_notes !== undefined);
}

export function isActive(status: JobStatus | null | undefined): boolean {
  return status === "queued" || status === "processing";
}

export function toggle(list: string[], value: string): string[] {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export const STATUS_LABEL: Record<JobStatus, string> = {
  queued: "Queued",
  processing: "Processing",
  completed: "Completed",
  failed: "Failed",
};
