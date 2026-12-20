// The one way the app talks to the API. Same-origin requests with the session cookie, the CSRF header
// on every call, and errors turned into ApiError with the server's code and plain message.

import type {
  FollowUps,
  OutreachMessage,
  OutreachOptions,
  OutreachPage,
  OutreachQuery,
  OutreachRecord,
  ContactScores,
  DayObjective,
  DayObjectiveInput,
  PriorityDay,
  PriorityObjective,
  Ranking,
  RankingQuery,
  ScoreRun,
  ArchiveImport,
  AssistStatus,
  Category,
  ChatReply,
  ChangeKind,
  Changes,
  Company,
  CompanyDetail,
  CompanyRow,
  Connection,
  ContactDetail,
  ContactHistory,
  ContactQuery,
  ContactRow,
  Dashboard,
  FactInput,
  FieldName,
  ImportBatch,
  ContactEventInput,
  ImportResult,
  Job,
  MatchReview,
  Page,
  PeopleOptions,
  PeopleSummary,
  Person,
  PersonInput,
  Preview,
  ResearchReply,
  ResultFilters,
  BuiltinRules,
  Rule,
  RuleInput,
  RowIssue,
  SortState,
  Stats,
  UnmatchedTitles,
  Upload,
  User,
} from "./types";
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

  /** Built-in categories, then the user's own. */
  categories: () => request<Category[]>("GET", "/categories"),
  createCategory: (label: string) => request<Category>("POST", "/categories", { json: { label } }),
  renameCategory: (key: string, label: string) => request<Category>("PATCH", `/categories/${key}`, { json: { label } }),
  deleteCategory: (key: string) => request<void>("DELETE", `/categories/${key}`),
  rules: () => request<Rule[]>("GET", "/rules"),
  createRule: (rule: RuleInput) => request<Rule>("POST", "/rules", { json: rule }),
  updateRule: (id: string, rule: RuleInput) => request<Rule>("PUT", `/rules/${id}`, { json: rule }),
  deleteRule: (id: string) => request<void>("DELETE", `/rules/${id}`),
  previewRule: (position: string, draft?: RuleInput, jobId?: string) =>
    request<Preview>("POST", "/rules/preview", { json: { position, draft: draft ?? null, job_id: jobId ?? null } }),
  builtinRules: () => request<BuiltinRules>("GET", "/rules/builtin"),
  assistStatus: () => request<AssistStatus>("GET", "/assist/status"),
  chat: (jobId: string, messages: { role: "user" | "assistant"; content: string }[]) =>
    request<ChatReply>("POST", `/jobs/${jobId}/assist/chat`, { json: { messages } }),
  research: (jobId: string, connectionId: string) =>
    request<ResearchReply>("POST", `/jobs/${jobId}/assist/research`, { json: { connection_id: connectionId } }),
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
  fixCategories: (jobId: string, connectionId: string, categories: string[]) =>
    request<Connection>("PUT", `/jobs/${jobId}/connections/${connectionId}/categories`, { json: { categories } }),
  resetCategories: (jobId: string, connectionId: string) =>
    request<Connection>("DELETE", `/jobs/${jobId}/connections/${connectionId}/categories`),
  unmatchedTitles: (jobId: string) =>
    request<UnmatchedTitles>("GET", `/jobs/${jobId}/unmatched-titles`, { params: new URLSearchParams({ limit: "100" }) }),
  changes: (jobId: string, against?: string) =>
    request<Changes>("GET", `/jobs/${jobId}/changes`, { params: new URLSearchParams(against ? { against } : {}) }),
  changeList: (jobId: string, kind: ChangeKind, page: number, against?: string) =>
    request<Page<Connection>>("GET", `/jobs/${jobId}/changes/${kind}`, {
      params: new URLSearchParams({ page: String(page), page_size: "20", ...(against ? { against } : {}) }),
    }),
  companies: (jobId: string, opts: { categories: string[]; q?: string; sort: "size" | "name"; page: number }) => {
    const params = new URLSearchParams({ sort: opts.sort, page: String(opts.page), page_size: "20" });
    for (const c of opts.categories) params.append("categories", c);
    if (opts.q?.trim()) params.set("q", opts.q.trim());
    return request<Page<Company>>("GET", `/jobs/${jobId}/companies`, { params });
  },
  stats: (jobId: string) => request<Stats>("GET", `/jobs/${jobId}/stats`),
  seniorityLevels: () => request<Category[]>("GET", "/meta/seniority"),
  peopleOptions: () => request<PeopleOptions>("GET", "/people/options"),
  peopleSummary: (jobId: string) => request<PeopleSummary>("GET", `/jobs/${jobId}/people/summary`),
  person: (jobId: string, connectionId: string) => request<Person>("GET", `/jobs/${jobId}/connections/${connectionId}/person`),
  savePerson: (jobId: string, connectionId: string, body: PersonInput) =>
    request<Person>("PUT", `/jobs/${jobId}/connections/${connectionId}/person`, { json: body }),
  forgetPerson: (jobId: string, connectionId: string) =>
    request<void>("DELETE", `/jobs/${jobId}/connections/${connectionId}/person`),
  addContact: (jobId: string, connectionId: string, body: ContactEventInput) =>
    request<Person>("POST", `/jobs/${jobId}/connections/${connectionId}/person/events`, { json: body }),
  deleteContact: (eventId: string) => request<void>("DELETE", `/people/events/${eventId}`),
  importPeople: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<ImportResult>("POST", "/people/import", { form });
  },
  // Phase 6: canonical records.
  dashboard: () => request<Dashboard>("GET", "/dashboard"),
  contacts: (query: ContactQuery) => request<Page<ContactRow>>("GET", "/contacts", { params: contactParams(query) }),
  contact: (id: string) => request<ContactDetail>("GET", `/contacts/${id}`),
  addFact: (id: string, body: FactInput) => request<ContactDetail>("POST", `/contacts/${id}/facts`, { json: body }),
  undoField: (id: string, field: FieldName) => request<void>("DELETE", `/contacts/${id}/fields/${field}`),
  companyList: (opts: { q?: string; sort?: "name" | "contacts"; order?: "asc" | "desc"; page: number; pageSize?: number }) => {
    const params = new URLSearchParams({ page: String(opts.page), page_size: String(opts.pageSize ?? 50) });
    if (opts.q?.trim()) params.set("q", opts.q.trim());
    if (opts.sort) params.set("sort", opts.sort);
    if (opts.order) params.set("order", opts.order);
    return request<Page<CompanyRow>>("GET", "/companies", { params });
  },
  company: (id: string) => request<CompanyDetail>("GET", `/companies/${id}`),
  importBatches: () => request<ImportBatch[]>("GET", "/import-batches"),
  // Phase 7: LinkedIn archive.
  archiveImports: () => request<ArchiveImport[]>("GET", "/archive-imports"),
  uploadArchive: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<ArchiveImport>("POST", "/archive-imports", { form });
  },
  applyArchive: (id: string, importConnections: boolean) =>
    request<ArchiveImport>("POST", `/archive-imports/${id}/apply`, { json: { import_connections: importConnections } }),
  discardArchive: (id: string) => request<void>("DELETE", `/archive-imports/${id}`),
  matchReviews: (status: MatchReview["status"], page: number) =>
    request<Page<MatchReview>>("GET", "/match-reviews", { params: new URLSearchParams({ status, page: String(page), page_size: "25" }) }),
  resolveReview: (id: string, action: "link" | "create" | "dismiss", contactId?: string) =>
    request<MatchReview>("POST", `/match-reviews/${id}/resolve`, { json: { action, contact_id: contactId ?? null } }),
  contactHistory: (id: string) => request<ContactHistory>("GET", `/contacts/${id}/history`),
  priorityObjectives: () => request<PriorityObjective[]>("GET", "/priorities/objectives"),
  priorityDay: (date: string) => request<PriorityDay>("GET", "/priorities/day", { params: new URLSearchParams({ date }) }),
  setPriorityDay: (date: string, body: DayObjectiveInput) =>
    request<DayObjective>("PUT", "/priorities/day", { json: body, params: new URLSearchParams({ date }) }),
  runPriorities: (date: string) => request<ScoreRun[]>("POST", "/priorities/runs", { json: { date } }),
  ranking: (q: RankingQuery) => {
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(q)) if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
    return request<Ranking>("GET", "/priorities/ranking", { params });
  },
  contactScores: (id: string) => request<ContactScores>("GET", `/contacts/${id}/scores`),
  outreachOptions: () => request<OutreachOptions>("GET", "/outreach/options"),
  outreachList: (today: string, q: OutreachQuery) => {
    const params = new URLSearchParams({ today });
    for (const [k, v] of Object.entries(q)) if (v !== undefined && v !== null && v !== "" && v !== false) params.set(k, String(v));
    return request<OutreachPage>("GET", "/outreach", { params });
  },
  outreach: (today: string, id: string) => request<OutreachRecord>("GET", `/outreach/${id}`, { params: new URLSearchParams({ today }) }),
  createOutreach: (today: string, body: { contact_id: string; purpose: string; channel?: string; objective_key?: string | null; notes?: string | null; with_draft?: boolean }) =>
    request<OutreachRecord>("POST", "/outreach", { json: body, params: new URLSearchParams({ today }) }),
  updateOutreach: (today: string, id: string, body: { status?: string; purpose?: string; channel?: string; next_follow_up_on?: string | null; clear_follow_up?: boolean; notes?: string | null }) =>
    request<OutreachRecord>("PATCH", `/outreach/${id}`, { json: body, params: new URLSearchParams({ today }) }),
  deleteOutreach: (id: string) => request<void>("DELETE", `/outreach/${id}`),
  addDraft: (today: string, id: string, body: string | null) =>
    request<OutreachMessage>("POST", `/outreach/${id}/drafts`, { json: { body }, params: new URLSearchParams({ today }) }),
  editDraft: (id: string, messageId: string, body: string) => request<OutreachMessage>("PUT", `/outreach/${id}/messages/${messageId}`, { json: { body } }),
  deleteDraft: (id: string, messageId: string) => request<void>("DELETE", `/outreach/${id}/messages/${messageId}`),
  approveDraft: (id: string, messageId: string) => request<OutreachMessage>("POST", `/outreach/${id}/messages/${messageId}/approve`),
  markSent: (id: string, messageId: string, sentAt: string | null) =>
    request<OutreachMessage>("POST", `/outreach/${id}/messages/${messageId}/sent`, { json: { sent_at: sentAt } }),
  logReply: (id: string, body: string, response: string, receivedAt: string | null) =>
    request<OutreachMessage>("POST", `/outreach/${id}/replies`, { json: { body, response, received_at: receivedAt } }),
  followUps: (today: string) => request<FollowUps>("GET", "/follow-ups", { params: new URLSearchParams({ today }) }),
  exportUrl: (id: string, filters: ResultFilters, sort: SortState) => `${BASE}/jobs/${id}/export.csv?${resultParams(filters, sort).toString()}`,
};

/** Query string for the contacts list: repeated keys for lists, nothing for empty values. */
export function contactParams(q: ContactQuery): URLSearchParams {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(q)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) for (const v of value) params.append(key, String(v));
    else params.set(key, String(value));
  }
  return params;
}

function filtersBody(f: ResultFilters): Record<string, unknown> {
  const body: Record<string, unknown> = {};
  if (f.categories.length) body.categories = f.categories;
  if (f.q) body.q = f.q;
  if (f.company) body.company = f.company;
  if (f.company_is) body.company_is = f.company_is;
  if (f.seniority.length) body.seniority = f.seniority;
  if (f.connected_from) body.connected_from = f.connected_from;
  if (f.connected_to) body.connected_to = f.connected_to;
  if (f.has_email !== undefined) body.has_email = f.has_email;
  if (f.missing.length) body.missing = f.missing;
  return body;
}
