// The one way the app talks to the API. Same-origin requests with the session cookie, the CSRF header
// on every call, and errors turned into ApiError with the server's code and plain message.

import type { Category, Connection, Job, Page, ResultFilters, RowIssue, SortState, Upload, User } from "./types";
import { resultParams } from "../lib/query";

const BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

async function request<T>(method: string, path: string, init: { json?: unknown; form?: FormData; params?: URLSearchParams } = {}): Promise<T> {
  const headers: Record<string, string> = { "X-Requested-With": "ConnectIQ" };
  let body: BodyInit | undefined;
  if (init.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(init.json);
  } else if (init.form) {
    body = init.form;
  }
  const query = init.params && init.params.toString() ? `?${init.params.toString()}` : "";
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}${query}`, { method, headers, body, credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "network.unreachable", "The server can't be reached. Check that ConnectIQ is running.");
  }
  if (response.status === 204) return undefined as T;
  const text = await response.text();
  const data: unknown = text ? safeJson(text) : undefined;
  if (!response.ok) {
    const error = (data as { error?: { code?: string; message?: string; details?: Record<string, unknown> } } | undefined)?.error;
    throw new ApiError(response.status, error?.code ?? `http.${response.status}`, error?.message ?? "Something went wrong.", error?.details ?? {});
  }
  return data as T;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

export const api = {
  me: () => request<User>("GET", "/auth/me"),
  login: (email: string, password: string) => request<User>("POST", "/auth/login", { json: { email, password } }),
  register: (email: string, password: string) => request<User>("POST", "/auth/register", { json: { email, password } }),
  logout: () => request<void>("POST", "/auth/logout"),

  categories: () => request<Category[]>("GET", "/meta/categories"),
  uploads: () => request<Page<Upload>>("GET", "/uploads", { params: new URLSearchParams({ page_size: "20" }) }),
  upload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Upload>("POST", "/uploads", { form });
  },
  getUpload: (id: string) => request<Upload>("GET", `/uploads/${id}`),
  deleteUpload: (id: string) => request<void>("DELETE", `/uploads/${id}`),
  process: (uploadId: string, filters: ResultFilters) =>
    request<Job>("POST", `/uploads/${uploadId}/process`, { json: { filters: filtersBody(filters) } }),
  job: (id: string) => request<Job>("GET", `/jobs/${id}`),
  retry: (id: string) => request<Job>("POST", `/jobs/${id}/retry`),
  connections: (id: string, filters: ResultFilters, sort: SortState, page: number, pageSize: number) =>
    request<Page<Connection>>("GET", `/jobs/${id}/connections`, { params: resultParams(filters, sort, { page, page_size: pageSize }) }),
  issues: (id: string, page: number) =>
    request<Page<RowIssue>>("GET", `/jobs/${id}/issues`, { params: new URLSearchParams({ page: String(page), page_size: "20" }) }),
  exportUrl: (id: string, filters: ResultFilters, sort: SortState) => `${BASE}/jobs/${id}/export.csv?${resultParams(filters, sort).toString()}`,
};

function filtersBody(f: ResultFilters): Record<string, unknown> {
  const body: Record<string, unknown> = {};
  if (f.categories.length) body.categories = f.categories;
  if (f.q) body.q = f.q;
  if (f.company) body.company = f.company;
  if (f.connected_from) body.connected_from = f.connected_from;
  if (f.connected_to) body.connected_to = f.connected_to;
  if (f.has_email !== undefined) body.has_email = f.has_email;
  if (f.missing.length) body.missing = f.missing;
  return body;
}
