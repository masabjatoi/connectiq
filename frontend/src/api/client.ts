// The one way the app talks to the API. Same-origin requests with the session cookie, the CSRF header
// on every call, and errors turned into ApiError with the server's code and plain message.

import type {
  AuthOptions,
  ExtensionInstallation,
  LinkedInHealth,
  PairingInfo,
  Publication,
  ContentCalendar,
  ContentOptions,
  ContentOverview,
  ContentPostDetail,
  ContentPostInput,
  ContentPostPage,
  ContentQuery,
  ContentSuggestion,
  Activity,
  ActivityInput,
  ActivityOptions,
  ActivityPage,
  ActivityReport,
  ContactFacets,
  Country,
  LogMessageInput,
  LogPage,
  SearchResult,
  Work,
  ProfileEstimate,
  ProfileLookupInput,
  CompanyFacts,
  CompanyField,
  DetectCountriesResult,
  EnrichmentOptions,
  EnrichmentRun,
  EnrichmentStatus,
  ResearchEstimate,
  ResearchInput,
  Analytics,
  CareerOptions,
  Evaluation,
  InterviewStage,
  Opportunity,
  OpportunityInput,
  OpportunityPage as CareerPage,
  OpportunityQuery,
  Resume,
  ResumeInput,
  SavedItem,
  SavedItemInput,
  SavedItemQuery,
  InboxPage,
  InboxShow,
  InboxThreadDetail,
  SavedPostsStatus,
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
import type {
  ActivityItem as FounderActivityItem,
  FindingInput,
  Founder,
  FounderDetail,
  FounderInput,
  FounderOptions,
  FounderRun,
  FounderSettings,
  FounderSummary,
  FounderUpdate,
  IdeaInput,
  PlanInput,
  ResearchEstimate as FounderEstimate,
  ResearchInput as FounderResearchInput,
  Weekly,
} from "../features/founders/types";
import { API_BASE, API_CREDENTIALS } from "../lib/apiBase";
import { resultParams } from "../lib/query";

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
    response = await fetch(`${API_BASE}${path}${query}`, { method, headers, body, credentials: API_CREDENTIALS });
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
  authOptions: () => request<AuthOptions>("GET", "/auth/options"),
  forgotPassword: (email: string) => request<void>("POST", "/auth/forgot-password", { json: { email } }),
  resetPassword: (token: string, password: string) => request<User>("POST", "/auth/reset-password", { json: { token, password } }),
  sendVerification: () => request<void>("POST", "/auth/send-verification"),
  verifyEmail: (token: string) => request<void>("POST", "/auth/verify-email", { json: { token } }),
  deleteAccount: (password: string) => request<{ status: string }>("POST", "/auth/delete-account", { json: { password } }),
  setSetupFinished: (finished: boolean) => request<User>("PUT", "/auth/setup", { json: { finished } }),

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
  contactFacets: () => request<ContactFacets>("GET", "/contacts/facets"),
  contentOptions: () => request<ContentOptions>("GET", "/content/options"),
  contentOverview: (today: string) => request<ContentOverview>("GET", "/content/overview", { params: new URLSearchParams({ today }) }),
  contentCalendar: (today: string, start: string, end: string) =>
    request<ContentCalendar>("GET", "/content/calendar", { params: new URLSearchParams({ today, start, end }) }),
  contentPosts: (today: string, q: ContentQuery) => {
    const params = new URLSearchParams({ today });
    for (const [k, v] of Object.entries(q)) {
      if (Array.isArray(v)) v.forEach((item) => params.append(k, String(item)));
      else if (v !== undefined && v !== null && v !== "" && v !== false) params.set(k, String(v));
    }
    return request<ContentPostPage>("GET", "/content/posts", { params });
  },
  contentPost: (id: string, today: string) => request<ContentPostDetail>("GET", `/content/posts/${id}`, { params: new URLSearchParams({ today }) }),
  createContentPost: (today: string, body: ContentPostInput) =>
    request<ContentPostDetail>("POST", "/content/posts", { json: body, params: new URLSearchParams({ today }) }),
  updateContentPost: (id: string, today: string, body: ContentPostInput) =>
    request<ContentPostDetail>("PATCH", `/content/posts/${id}`, { json: body, params: new URLSearchParams({ today }) }),
  restoreContentPost: (id: string, revisionId: string, today: string) =>
    request<ContentPostDetail>("POST", `/content/posts/${id}/restore/${revisionId}`, { params: new URLSearchParams({ today }) }),
  improveContentPost: (id: string, instruction: string | null) =>
    request<ContentSuggestion>("POST", `/content/posts/${id}/improve`, { json: { instruction } }),
  deleteContentPost: (id: string) => request<void>("DELETE", `/content/posts/${id}`),
  // LinkedIn's official API, publishing, and paired browser extensions.
  linkedin: () => request<LinkedInHealth>("GET", "/integrations/linkedin"),
  connectLinkedIn: () => request<{ authorize_url: string }>("POST", "/integrations/linkedin/connect"),
  checkLinkedIn: () => request<LinkedInHealth>("POST", "/integrations/linkedin/check"),
  disconnectLinkedIn: () => request<void>("DELETE", "/integrations/linkedin"),
  publications: (page: number, pageSize: number) =>
    request<Page<Publication>>("GET", "/publications", { params: new URLSearchParams({ page: String(page), page_size: String(pageSize) }) }),
  postPublications: (postId: string) => request<Publication[]>("GET", `/content/posts/${postId}/publications`),
  publishPost: (postId: string, scheduledFor: string | null) =>
    request<Publication>("POST", `/content/posts/${postId}/publications`, { json: { scheduled_for: scheduledFor } }),
  cancelPublication: (id: string) => request<Publication>("POST", `/publications/${id}/cancel`),
  retryPublication: (id: string) => request<Publication>("POST", `/publications/${id}/retry`, { json: { scheduled_for: null } }),
  checkPublication: (id: string, onLinkedIn: boolean, url: string | null) =>
    request<Publication>("POST", `/publications/${id}/check`, { json: { on_linkedin: onLinkedIn, url } }),
  extensionInstallations: () => request<ExtensionInstallation[]>("GET", "/extension/installations"),
  revokeExtension: (id: string) => request<void>("DELETE", `/extension/installations/${id}`),
  pairing: (id: string) => request<PairingInfo>("GET", `/extension/pairings/${id}`),
  approvePairing: (id: string, code: string) => request<void>("POST", `/extension/pairings/${id}/approve`, { json: { code } }),
  countries: () => request<Country[]>("GET", "/countries"),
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
  // Company research and country detection.
  enrichmentOptions: () => request<EnrichmentOptions>("GET", "/enrichment/options"),
  enrichmentStatus: () => request<EnrichmentStatus>("GET", "/enrichment/status"),
  detectCountries: () => request<DetectCountriesResult>("POST", "/enrichment/detect-countries"),
  researchEstimate: (body: ResearchInput) => {
    const params = new URLSearchParams({
      limit: String(body.limit),
      min_people: String(body.min_people),
      use_web: String(body.use_web),
      redo: String(body.redo),
    });
    return request<ResearchEstimate>("GET", "/enrichment/estimate", { params });
  },
  startResearch: (body: ResearchInput) => request<EnrichmentRun>("POST", "/enrichment/runs", { json: body }),
  researchRun: (id: string) => request<EnrichmentRun>("GET", `/enrichment/runs/${id}`),
  stopResearch: (id: string) => request<EnrichmentRun>("POST", `/enrichment/runs/${id}/stop`),
  profileEstimate: (q: { objective?: string; contactId?: string; everyone?: boolean; limit: number; redo: boolean }) => {
    const params = new URLSearchParams({ limit: String(q.limit), redo: String(q.redo) });
    if (q.objective) params.set("objective", q.objective);
    if (q.contactId) params.set("contact_id", q.contactId);
    if (q.everyone) params.set("everyone", "true");
    return request<ProfileEstimate>("GET", "/enrichment/profiles/estimate", { params });
  },
  startProfileLookup: (body: ProfileLookupInput) => request<EnrichmentRun>("POST", "/enrichment/profile-runs", { json: body }),
  companyFacts: (id: string) => request<CompanyFacts>("GET", `/companies/${id}/facts`),
  addCompanyFact: (id: string, body: { field: CompanyField; value: string | null; note?: string; source_url?: string }) =>
    request<CompanyFacts>("POST", `/companies/${id}/facts`, { json: body }),
  withdrawCompanyFact: (id: string, field: CompanyField) => request<CompanyFacts>("DELETE", `/companies/${id}/facts/${field}`),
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
    for (const [k, v] of Object.entries(q)) {
      if (Array.isArray(v)) v.forEach((item) => params.append(k, String(item)));
      else if (v !== undefined && v !== null && v !== "" && v !== false) params.set(k, String(v));
    }
    return request<Ranking>("GET", "/priorities/ranking", { params });
  },
  contactScores: (id: string) => request<ContactScores>("GET", `/contacts/${id}/scores`),
  founderOptions: () => request<FounderOptions>("GET", "/founders/options"),
  founders: (query: object) => request<Page<Founder>>("GET", "/founders", { params: queryParams(query) }),
  founder: (id: string) => request<FounderDetail>("GET", `/founders/${id}`),
  addFounder: (body: FounderInput) => request<FounderDetail>("POST", "/founders", { json: body }),
  updateFounder: (id: string, body: FounderUpdate) => request<FounderDetail>("PATCH", `/founders/${id}`, { json: body }),
  deleteFounder: (id: string) => request<void>("DELETE", `/founders/${id}`),
  addFinding: (id: string, body: FindingInput) => request<FounderDetail>("POST", `/founders/${id}/findings`, { json: body }),
  replaceFinding: (id: string, findingId: string, body: FindingInput) =>
    request<FounderDetail>("PUT", `/founders/${id}/findings/${findingId}`, { json: body }),
  removeFinding: (id: string, findingId: string) => request<FounderDetail>("DELETE", `/founders/${id}/findings/${findingId}`),
  addIdea: (id: string, body: IdeaInput) => request<FounderDetail>("POST", `/founders/${id}/ideas`, { json: body }),
  editIdea: (id: string, ideaId: string, body: IdeaInput) => request<FounderDetail>("PUT", `/founders/${id}/ideas/${ideaId}`, { json: body }),
  removeIdea: (id: string, ideaId: string) => request<FounderDetail>("DELETE", `/founders/${id}/ideas/${ideaId}`),
  savePlan: (id: string, body: PlanInput) => request<FounderDetail>("PUT", `/founders/${id}/plan`, { json: body }),
  draftFounderMessage: (id: string, today: string) =>
    request<{ outreach_id: string }>("POST", `/founders/${id}/draft`, { params: new URLSearchParams({ today }) }),
  logEngagement: (id: string, body: { what: string; details: string | null; on: string }) =>
    request<FounderDetail>("POST", `/founders/${id}/engagements`, { json: body }),
  founderSummary: (today: string) => request<FounderSummary>("GET", "/founders/summary", { params: new URLSearchParams({ today }) }),
  founderWeekly: (today: string, hours: number | null) => request<Weekly>("GET", "/founders/weekly", { params: queryParams({ today, hours }) }),
  founderActivity: () => request<FounderActivityItem[]>("GET", "/founders/activity"),
  compareFounders: (ids: string[]) => request<FounderDetail[]>("GET", "/founders/compare", { params: queryParams({ ids }) }),
  founderSettings: () => request<FounderSettings>("GET", "/founders/settings"),
  saveFounderSettings: (body: FounderSettings) => request<FounderSettings>("PUT", "/founders/settings", { json: body }),
  estimateFounderResearch: (body: FounderResearchInput) => request<FounderEstimate>("POST", "/founders/research/estimate", { json: body }),
  startFounderResearch: (body: FounderResearchInput) => request<FounderRun>("POST", "/founders/research", { json: body }),
  discoverFounders: (body: { place: string; sector?: string }) => request<FounderRun>("POST", "/founders/discover", { json: body }),
  founderRuns: () => request<FounderRun[]>("GET", "/founders/runs"),

  outreachOptions: () => request<OutreachOptions>("GET", "/outreach/options"),
  outreachList: (today: string, q: OutreachQuery) => {
    const params = new URLSearchParams({ today });
    for (const [k, v] of Object.entries(q)) if (v !== undefined && v !== null && v !== "" && v !== false) params.set(k, String(v));
    return request<OutreachPage>("GET", "/outreach", { params });
  },
  outreach: (today: string, id: string) => request<OutreachRecord>("GET", `/outreach/${id}`, { params: new URLSearchParams({ today }) }),
  createOutreach: (today: string, body: { contact_id: string; purpose: string; channel?: string; objective_key?: string | null; notes?: string | null; with_draft?: boolean; opportunity_id?: string | null; reason?: string | null }) =>
    request<OutreachRecord>("POST", "/outreach", { json: body, params: new URLSearchParams({ today }) }),
  updateOutreach: (today: string, id: string, body: { status?: string; purpose?: string; channel?: string; next_follow_up_on?: string | null; follow_up_reason?: string | null; clear_follow_up?: boolean; notes?: string | null; opportunity_id?: string | null }) =>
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
  activityOptions: () => request<ActivityOptions>("GET", "/activities/options"),
  activities: (today: string, q: Record<string, string | number | boolean | undefined | null>) => {
    const params = new URLSearchParams({ today });
    for (const [k, v] of Object.entries(q)) if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
    return request<ActivityPage>("GET", "/activities", { params });
  },
  activity: (today: string, id: string) => request<Activity>("GET", `/activities/${id}`, { params: new URLSearchParams({ today }) }),
  createActivity: (today: string, body: ActivityInput) =>
    request<Activity>("POST", "/activities", { json: body, params: new URLSearchParams({ today }) }),
  updateActivity: (today: string, id: string, body: ActivityInput) =>
    request<Activity>("PATCH", `/activities/${id}`, { json: body, params: new URLSearchParams({ today }) }),
  deleteActivity: (id: string) => request<void>("DELETE", `/activities/${id}`),
  work: (today: string) => request<Work>("GET", "/work", { params: new URLSearchParams({ today }) }),
  activityLog: (today: string, q: Record<string, string | number | undefined | null>) => {
    const params = new URLSearchParams({ today });
    for (const [k, v] of Object.entries(q)) if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
    return request<LogPage>("GET", "/activity-log", { params });
  },
  activityReport: (today: string, period: string) =>
    request<ActivityReport>("GET", "/activity/report", { params: new URLSearchParams({ today, period }) }),
  search: (today: string, q: string, limit = 5, types?: string) => {
    const params = new URLSearchParams({ today, q, limit: String(limit) });
    if (types) params.set("types", types);
    return request<SearchResult>("GET", "/search", { params });
  },
  searchFull: (today: string, q: string, f: { types?: string; since?: string; until?: string }) => {
    const params = new URLSearchParams({ today, q, limit: "20" });
    for (const [k, v] of Object.entries(f)) if (v) params.set(k, v);
    return request<SearchResult>("GET", "/search", { params });
  },
  logMessage: (today: string, body: LogMessageInput) =>
    request<unknown>("POST", "/outreach/log", { json: body, params: new URLSearchParams({ today }) }),
  inbox: (q: { show: InboxShow; q?: string; page: number; page_size: number }) => request<InboxPage>("GET", "/inbox", { params: plainParams({ ...q }) }),
  inboxThread: (key: string) => request<InboxThreadDetail>("GET", `/inbox/${key}`),
  careerOptions: () => request<CareerOptions>("GET", "/career/options"),
  opportunities: (today: string, q: OpportunityQuery) =>
    request<CareerPage>("GET", "/opportunities", { params: plainParams({ today, ...q }) }),
  opportunity: (today: string, id: string) => request<Opportunity>("GET", `/opportunities/${id}`, { params: plainParams({ today }) }),
  createOpportunity: (today: string, body: OpportunityInput) =>
    request<Opportunity>("POST", "/opportunities", { json: body, params: plainParams({ today }) }),
  updateOpportunity: (today: string, id: string, body: OpportunityInput) =>
    request<Opportunity>("PATCH", `/opportunities/${id}`, { json: body, params: plainParams({ today }) }),
  deleteOpportunity: (id: string) => request<void>("DELETE", `/opportunities/${id}`),
  addStage: (today: string, id: string, body: { name: string; scheduled_at?: string | null; outcome?: string; notes?: string | null }) =>
    request<InterviewStage>("POST", `/opportunities/${id}/stages`, { json: body, params: plainParams({ today }) }),
  updateStage: (today: string, id: string, stageId: string, body: Partial<Omit<InterviewStage, "id" | "position">>) =>
    request<InterviewStage>("PATCH", `/opportunities/${id}/stages/${stageId}`, { json: body, params: plainParams({ today }) }),
  deleteStage: (id: string, stageId: string) => request<void>("DELETE", `/opportunities/${id}/stages/${stageId}`),
  resumes: () => request<Resume[]>("GET", "/resumes"),
  createResume: (body: ResumeInput) => request<Resume>("POST", "/resumes", { json: body }),
  updateResume: (id: string, body: ResumeInput) => request<Resume>("PATCH", `/resumes/${id}`, { json: body }),
  deleteResume: (id: string) => request<void>("DELETE", `/resumes/${id}`),
  savedItems: (q: SavedItemQuery) => request<Page<SavedItem>>("GET", "/saved-items", { params: plainParams({ ...q }) }),
  createSavedItem: (body: SavedItemInput) => request<SavedItem>("POST", "/saved-items", { json: body }),
  updateSavedItem: (id: string, body: SavedItemInput) => request<SavedItem>("PATCH", `/saved-items/${id}`, { json: body }),
  savedPostsStatus: () => request<SavedPostsStatus>("GET", "/saved-items/posts/status"),
  collectSavedPosts: () => request<SavedPostsStatus>("POST", "/saved-items/posts/collect"),
  savedMediaUrl: (id: string) => `${API_BASE}/saved-items/media/${id}`,
  deleteSavedItem: (id: string) => request<void>("DELETE", `/saved-items/${id}`),
  analytics: (today: string, q: { since?: string; until?: string; country?: string }) =>
    request<Analytics>("GET", "/analytics", { params: plainParams({ today, ...q }) }),
  evaluation: (objective: string) => request<Evaluation>("GET", `/priorities/evaluation/${objective}`),
  setFeedback: (objective: string, contactId: string, label: "relevant" | "not_relevant" | null) =>
    request<void>("PUT", `/priorities/feedback/${objective}/${contactId}`, { json: { label } }),
  exportUrl: (id: string, filters: ResultFilters, sort: SortState) => `${API_BASE}/jobs/${id}/export.csv?${resultParams(filters, sort).toString()}`,
};

/** A query string from plain values, leaving out empty ones (false is kept out too: the API's default). */
export function plainParams(q: Record<string, string | number | boolean | undefined | null>): URLSearchParams {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(q)) {
    if (value === undefined || value === null || value === "" || value === false) continue;
    params.set(key, String(value));
  }
  return params;
}

/** Query string for the contacts list: repeated keys for lists, nothing for empty values. */
export const contactParams = (q: ContactQuery): URLSearchParams => queryParams(q);

function queryParams(q: object): URLSearchParams {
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
