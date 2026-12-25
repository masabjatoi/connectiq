// Shapes returned by the ConnectIQ API (backend/app/modules/*/schemas.py).

export interface User {
  id: string;
  email: string;
  email_verified: boolean;
  /** Nothing else works until the address is confirmed. */
  must_verify_email: boolean;
  /** This server can send email. */
  email_ready: boolean;
  setup_finished: boolean;
}

export interface AuthOptions {
  registration_open: boolean;
  email_ready: boolean;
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
  /** What you saved about this person; null when nothing is saved or the row has no profile URL. */
  person?: PersonSummary | null;
}

export type PersonStatus =
  | "not_contacted"
  | "to_contact"
  | "contacted"
  | "replied"
  | "in_conversation"
  | "not_interested"
  | "do_not_contact";

export interface PersonSummary {
  country: string | null;
  status: PersonStatus;
  score: number | null;
  tags: string[];
  next_follow_up: string | null;
  last_contacted_on: string | null;
  has_notes: boolean;
}

export interface PersonInput {
  country: string | null;
  location: string | null;
  status: PersonStatus;
  score: number | null;
  tags: string[];
  notes: string | null;
  next_follow_up: string | null;
  last_contacted_on: string | null;
}

export interface ContactEvent {
  id: string;
  occurred_on: string;
  channel: "linkedin" | "email" | "call" | "meeting" | "other";
  direction: "outbound" | "inbound";
  summary: string | null;
  created_at: string;
}

export type ContactEventInput = Omit<ContactEvent, "id" | "created_at">;

export interface Person extends PersonInput {
  profile_key: string | null;
  /** False: nothing saved yet (defaults shown). */
  saved: boolean;
  updated_at: string | null;
  events: ContactEvent[];
}

export interface ValueCount {
  value: string;
  count: number;
}

export interface PeopleOptions {
  statuses: Category[];
  channels: Category[];
  countries: ValueCount[];
  tags: ValueCount[];
}

export interface PeopleSummary {
  connections: number;
  with_record: number;
  by_status: CategoryCount[];
  follow_ups_due: number;
  tracked_not_in_file: number;
}

export interface ImportResult {
  rows: number;
  created: number;
  updated: number;
  unchanged: number;
  skipped: number;
  in_your_files: number;
  problems: Record<string, number>;
  columns: string[];
  ignored_columns: string[];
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
  /** Saved details. "not_contacted" includes people with nothing saved. */
  status: PersonStatus[];
  country: string[];
  tags: string[];
  /** True: next follow-up today or earlier (open people only). */
  follow_up_due?: boolean;
  has_notes?: boolean;
}

export interface SortState {
  sort?: "name" | "company" | "position" | "connected_on" | "row_number" | "follow_up" | "last_contacted" | "score";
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

export interface AssistModel {
  provider: string;
  model: string;
  /** 0 when ready; otherwise it failed lately (e.g. its quota ran out) and the others are tried first. */
  resting_seconds: number;
}

export interface AssistStatus {
  chat: boolean;
  research: boolean;
  provider: string | null;
  model: string | null;
  /** The main model, then its fallbacks, in the order they're tried. */
  models: AssistModel[];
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
  /** The result is kept as a research note on the contact (Saved Posts & research). */
  saved_item_id: string | null;
}

// Phase 6: canonical contacts, companies, provenance, import history, dashboard.

export type FieldName = "position" | "company" | "email" | "country" | "city";
export type FieldState = "manually_verified" | "verified" | "unverified" | "inferred" | "unknown" | "conflicting";

export interface ContactRow {
  id: string;
  profile_url: string | null;
  first_name: string | null;
  last_name: string | null;
  full_name: string | null;
  position: string | null;
  company_name: string | null;
  company_id: string | null;
  email: string | null;
  country: string | null;
  city: string | null;
  connected_on: string | null;
  categories: string[];
  seniority: string;
  field_status: Partial<Record<FieldName, FieldState>>;
  in_latest_import: boolean;
  messages_sent: number;
  messages_received: number;
  last_message_at: string | null;
}

export interface Candidate {
  fact_id: string | null;
  value: string | null;
  status: string;
  source: string;
  observed_at: string | null;
  confidence: string | null;
  note: string | null;
  evidence_url: string | null;
  current: boolean;
  winner: boolean;
}

export interface ContactField {
  field: FieldName;
  value: string | null;
  state: FieldState;
  source: string | null;
  observed_at: string | null;
  candidates: Candidate[];
  conflicts: Candidate[];
}

export interface ImportRow {
  connection_id: string;
  job_id: string;
  batch_id: string | null;
  source_filename: string | null;
  uploaded_at: string | null;
  row_number: number;
  position: string | null;
  company: string | null;
  email: string | null;
  connected_on: string | null;
  categories: string[];
  seniority: string;
  latest: boolean;
}

export interface AuditEntry {
  action: string;
  actor: string;
  changes: Record<string, unknown>;
  created_at: string;
}

export interface ContactDetail {
  id: string;
  profile_key: string | null;
  profile_url: string | null;
  first_name: string | null;
  last_name: string | null;
  full_name: string | null;
  connected_on: string | null;
  categories: string[];
  seniority: string;
  company: { id: string; name: string } | null;
  fields: ContactField[];
  imports: ImportRow[];
  first_seen: string | null;
  in_latest_import: boolean;
  saved: Person;
  audit: AuditEntry[];
  created_at: string;
  updated_at: string;
}

export interface FactInput {
  field: FieldName;
  value: string | null;
  note?: string | null;
  source_url?: string | null;
}

export interface ContactQuery {
  q?: string;
  categories?: string[];
  seniority?: string[];
  company_id?: string;
  country?: string[];
  city?: string[];
  has_email?: boolean;
  missing?: FieldName[];
  field?: FieldName;
  state?: FieldState;
  in_latest_import?: boolean;
  has_messages?: boolean;
  replied?: boolean;
  industry?: string[];
  outreach?: string[];
  connected_from?: string;
  connected_to?: string;
  sort?: string;
  order?: "asc" | "desc";
  page?: number;
  page_size?: number;
}

export interface Country {
  name: string;
  code: string;
  count: number;
}

export interface Facet {
  key: string;
  label: string;
  count: number;
}

export interface CityFacet {
  name: string;
  country: string | null;
  count: number;
}

export interface ContactFacets {
  countries: Country[];
  cities: CityFacet[];
  industries: Facet[];
  outreach_statuses: Facet[];
}

export interface CompanyRow {
  id: string;
  name: string;
  company_key: string;
  contacts: number;
  website: string | null;
  hq_country: string | null;
  industry: string | null;
  field_status: Partial<Record<CompanyField, FieldState>>;
  researched_at: string | null;
}

// Company research and country detection.
export type CompanyField = "industry" | "hq_country" | "website" | "size_band" | "description";

export interface EnrichmentOptions {
  industries: string[];
  countries: string[];
  size_bands: string[];
}

export interface EnrichmentCoverage {
  contacts: number;
  contacts_with_country: number;
  country_by_status: Record<string, number>;
  companies: number;
  companies_researched: number;
  companies_with_industry: number;
  companies_with_hq_country: number;
  people_with_company_industry: number;
  people_with_company_hq: number;
  industry_by_status: Record<string, number>;
  ai_ready: boolean;
  web_ready: boolean;
  contacts_looked_up: number;
  profiles_ready: boolean;
}

export interface EnrichmentRun {
  id: string;
  kind: "company_research" | "profile_lookup";
  status: "queued" | "processing" | "completed" | "failed" | "stopped";
  use_web: boolean;
  total: number;
  processed: number;
  updated: number;
  unknown: number;
  model_calls: number;
  searches: number;
  error_code: string | null;
  error_message: string | null;
  summary: Record<string, unknown>;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface EnrichmentStatus {
  coverage: EnrichmentCoverage;
  latest_run: EnrichmentRun | null;
  latest_profile_run: EnrichmentRun | null;
}

// Public-profile lookup (Bright Data): the top of a ranking, or chosen people.
export interface ProfileLookupInput {
  objective?: string;
  contact_ids?: string[];
  /** Newest connections first, when neither of the above is given. */
  everyone?: boolean;
  limit: number;
  redo: boolean;
}

export interface ProfileEstimate {
  profiles: number;
  cost: number | null;
  ready: boolean;
}

export interface DetectCountriesResult {
  people_found: number;
  people_added: number;
  people_removed: number;
  companies_found: number;
  companies_added: number;
  by_country: Record<string, number>;
}

export interface ResearchEstimate {
  companies: number;
  people: number;
  model_calls: number;
  searches: number;
  ai_ready: boolean;
  web_ready: boolean;
}

export interface ResearchInput {
  limit: number;
  min_people: number;
  use_web: boolean;
  redo: boolean;
}

export interface CompanyFact {
  id: string;
  field: CompanyField;
  value: string | null;
  status: string;
  source: string;
  confidence: number | null;
  note: string | null;
  evidence_url: string | null;
  evidence_excerpt: string | null;
  actor: string;
  observed_at: string;
  current: boolean;
}

export interface CompanyFacts {
  company_id: string;
  values: Record<CompanyField, string | null>;
  field_status: Partial<Record<CompanyField, FieldState>>;
  researched_at: string | null;
  facts: CompanyFact[];
}

export interface CompanyDetail extends CompanyRow {
  domain: string | null;
  size_band: string | null;
  description: string | null;
  careers_url: string | null;
  last_verified_at: string | null;
  spellings: string[];
}

export interface ImportBatch {
  id: string;
  kind: string;
  job_id: string | null;
  source_filename: string | null;
  uploaded_at: string | null;
  status: "applied" | "removed";
  rows: number;
  contacts_new: number;
  contacts_existing: number;
  rows_unlinked: number;
  changes: Record<string, number>;
  applied_at: string;
  removed_at: string | null;
}

export interface Dashboard {
  network: {
    contacts: number;
    in_latest_import: number;
    new_in_latest_import: number;
    not_in_latest_import: number;
    companies: number;
    with_email: number;
    with_country: number;
    with_your_details: number;
    with_conflicts: number;
  };
  field_states: Record<FieldName, Record<FieldState, number>>;
  outreach: {
    people_with_saved_details: number;
    contacts_logged: number;
    people_contacted: number;
    people_replied: number;
    follow_ups_due: number;
    outreach_open: number;
    outreach_messages_sent: number;
    outreach_replies: number;
    outreach_people_contacted: number;
    outreach_people_replied: number;
    response_rate: number | null;
    follow_ups_overdue: number;
    outreach_follow_ups_due: number;
    drafts_awaiting_approval: number;
    meetings_scheduled: number;
    opportunities_identified: number;
  };
  messages: {
    messages_sent: number;
    messages_received: number;
    conversations: number;
    people_messaged: number;
    people_who_replied: number;
    invitations_sent: number;
    invitations_received: number;
    to_review: number;
  };
  career: {
    opportunities: number;
    open: number;
    in_progress: number;
    applications: number;
    interviewing: number;
    offers: number;
    referrals: number;
    freelance_leads: number;
    collaborations: number;
    next_actions_due: number;
  };
  research: {
    saved_items: number;
    saved_posts: number;
    saved_unread: number;
    research_notes: number;
    companies_researched: number;
    ai_calls_30d: number;
    searches_30d: number;
    tokens_30d: number;
    estimated_cost_30d: number | null;
  };
  latest_import: {
    id: string;
    source_filename: string | null;
    uploaded_at: string | null;
    applied_at: string;
    rows: number;
    contacts_new: number;
    contacts_existing: number;
    rows_unlinked: number;
  } | null;
  imports: number;
}

// Phase 7: LinkedIn archive import, review queue, message history.
export interface ArchivePreview {
  owner_detected: boolean;
  connections?: {
    rows: number;
    people: number;
    already_imported: boolean;
    new_contacts: number;
    existing_contacts: number;
    changed: Record<string, number>;
    rows_without_url: number;
    duplicate_rows: number;
    missing: Record<string, number>;
  };
  messages?: {
    messages: number;
    new_messages: number;
    already_imported: number;
    conversations: number;
    new_conversations: number;
    sent_by_you: number;
    received: number;
    first_at: string | null;
    last_at: string | null;
    group_conversations: number;
    people_with_url: number;
    matched_contacts: number;
    not_connections: number;
    conversations_without_url: number;
    to_review: number;
    name_suggestions: number;
    ambiguous_names: number;
  };
  invitations?: {
    invitations: number;
    new_invitations: number;
    already_imported: number;
    sent_by_you: number;
    received: number;
    matched_contacts: number;
    not_connections: number;
    with_note: number;
  };
  later: { file: string; rows: number; what: string }[];
  ignored_files: number;
}

export interface ArchiveResult {
  messages?: { messages_added: number; conversations: number; people_linked: number; sent_to_review: number };
  invitations?: { invitations_added: number; linked: number; not_connections: number };
  connections?: { status: "already_imported" | "processing" | "skipped"; job_id?: string };
}

export interface ArchiveImport {
  id: string;
  filename: string;
  size_bytes: number;
  status: "previewed" | "applied" | "discarded";
  owner_detected: boolean;
  preview: ArchivePreview;
  result: ArchiveResult;
  connections_upload_id: string | null;
  created_at: string;
  applied_at: string | null;
  duplicate: boolean;
}

export interface MatchReview {
  id: string;
  reason: "not_a_connection" | "no_profile_url";
  status: "open" | "linked" | "created" | "dismissed";
  display_name: string | null;
  profile_url: string | null;
  candidates: { contact_id: string; full_name: string | null; why: string }[];
  conversation_title: string | null;
  conversation_messages: number;
  last_message_at: string | null;
  resolved_contact_id: string | null;
  resolved_by: string | null;
}

export interface HistoryMessage {
  id: string;
  direction: "outbound" | "inbound";
  sender_name: string | null;
  sent_at: string | null;
  subject: string | null;
  body: string | null;
  has_attachments: boolean;
}

export interface ContactHistory {
  messages_sent: number;
  messages_received: number;
  first_message_at: string | null;
  last_message_at: string | null;
  last_reply_at: string | null;
  conversations: {
    id: string;
    title: string | null;
    folder: string | null;
    message_count: number;
    first_message_at: string | null;
    last_message_at: string | null;
    messages: HistoryMessage[];
  }[];
  invitations: { id: string; direction: "outgoing" | "incoming"; sent_at: string | null; message: string | null }[];
}

// --- Phase 8: daily priorities -------------------------------------------------------------------------------

export type Dimension = "fit" | "opportunity" | "relationship" | "evidence";
export type Confidence = "low" | "medium" | "high";

export interface PriorityObjective {
  key: string;
  label: string;
  description: string;
  default_countries: string[];
  current_version: number | null;
  last_run_at: string | null;
}

export interface DayObjectiveInput {
  primary_objective: string;
  secondary_objective: string | null;
  countries: string[];
  industries: string[];
  company_types: string[];
  work_arrangement: string | null;
  notes: string | null;
}

export interface DayObjective extends DayObjectiveInput {
  id: string;
  for_date: string;
  updated_at: string;
}

export interface PriorityDay {
  date: string;
  objective: DayObjective | null;
  previous: DayObjective | null;
}

export interface ScoreRun {
  id: string;
  objective_key: string;
  model_version: number;
  engine_version: number;
  preferences: Record<string, unknown>;
  candidates: number;
  rescored: number;
  unchanged: number;
  dropped: number;
  started_at: string;
  finished_at: string;
}

export interface ScoreFactor {
  dimension: Dimension;
  label: string;
  points: number;
  evidence: string;
}

export interface ContactScore {
  objective_key: string;
  model_version: number;
  score: number;
  dimensions: Record<Dimension, number>;
  positives: ScoreFactor[];
  negatives: ScoreFactor[];
  missing: string[];
  confidence: Confidence;
  recommended_action: string;
  computed_at: string;
}

export interface RankedContact {
  contact_id: string;
  full_name: string | null;
  position: string | null;
  company_name: string | null;
  country: string | null;
  profile_url: string | null;
  email: string | null;
  status: string | null;
  messages_sent: number;
  messages_received: number;
  last_message_at: string | null;
  score: ContactScore;
  feedback: "relevant" | "not_relevant" | null;
}

export interface Ranking extends Page<RankedContact> {
  objective_key: string;
  model_version: number | null;
  last_run: ScoreRun | null;
  missing_counts: Record<string, number>;
}

export interface RankingQuery {
  objective: string;
  confidence?: Confidence;
  missing?: string;
  q?: string;
  /** Only people who live in these countries (exact). */
  country?: string[];
  /** With country: also people whose country isn't known. */
  unknown_country?: boolean;
  sort?: string;
  order?: "asc" | "desc";
  page: number;
  page_size: number;
}

export interface ContactScores {
  current: ContactScore[];
  history: ContactScore[];
}

// --- Phase 9: outreach CRM -----------------------------------------------------------------------------------

export interface OutreachMessage {
  id: string;
  direction: "outbound" | "inbound";
  channel: string;
  state: "draft" | "approved" | "sent" | "received";
  subject: string | null;
  body: string;
  source: string;
  approved_at: string | null;
  occurred_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface OutreachContact {
  id: string;
  full_name: string | null;
  position: string | null;
  company_name: string | null;
  profile_url: string | null;
  email: string | null;
}

export interface OutreachRecord {
  id: string;
  contact: OutreachContact;
  purpose: string;
  purpose_label: string;
  objective_key: string | null;
  channel: string;
  status: string;
  effective_status: string;
  status_label: string;
  next_follow_up_on: string | null;
  follow_up_reason: string | null;
  /** You wrote last: writing again needs a reason. */
  unanswered: boolean;
  follow_up_count: number;
  last_contacted_at: string | null;
  last_response_at: string | null;
  response: string;
  notes: string | null;
  closed_at: string | null;
  opportunity_id: string | null;
  created_at: string;
  updated_at: string;
  next_step: string;
  reply_detected_at: string | null;
  messages: OutreachMessage[] | null;
}

export interface OutreachPage extends Page<OutreachRecord> {
  counts: Record<string, number>;
}

export interface OutreachOptions {
  statuses: { key: string; label: string }[];
  manual_statuses: string[];
  purposes: { key: string; label: string }[];
  channels: string[];
}

export interface OutreachQuery {
  status?: string;
  purpose?: string;
  contact_id?: string;
  opportunity_id?: string;
  q?: string;
  open_only?: boolean;
  page: number;
  page_size: number;
}

// Phase 10: opportunities and applications, resumes, saved items, analytics, ranking evaluation.

export interface Ref {
  id: string;
  name: string;
}

export interface Option {
  key: string;
  label: string;
}

export interface CareerOptions {
  kinds: Option[];
  statuses: Option[];
  closed_statuses: string[];
  methods: Option[];
  arrangements: string[];
  stage_outcomes: string[];
  item_kinds: Option[];
}

export interface Resume {
  id: string;
  name: string;
  target_role: string | null;
  link: string | null;
  notes: string | null;
  is_default: boolean;
  source: string;
  used_by: number;
}

export type ResumeInput = Partial<Pick<Resume, "name" | "target_role" | "link" | "notes" | "is_default">>;

export interface InterviewStage {
  id: string;
  position: number;
  name: string;
  scheduled_at: string | null;
  outcome: "scheduled" | "waiting" | "passed" | "failed" | "cancelled";
  notes: string | null;
}

export interface Opportunity {
  id: string;
  kind: string;
  title: string;
  company_name: string | null;
  company: Ref | null;
  contact: Ref | null;
  country: string | null;
  work_arrangement: "remote" | "hybrid" | "onsite" | "unknown";
  source_url: string | null;
  status: string;
  application_method: string | null;
  resume: Ref | null;
  discovered_on: string | null;
  applied_on: string | null;
  deadline: string | null;
  next_action: string | null;
  next_action_on: string | null;
  overdue: boolean;
  notes: string | null;
  source: "manual" | "linkedin_archive" | "research";
  stages: InterviewStage[];
  outreach_count: number;
  created_at: string;
  updated_at: string;
}

export interface OpportunityInput {
  kind?: string;
  title?: string;
  company_name?: string | null;
  contact_id?: string | null;
  country?: string | null;
  work_arrangement?: string;
  source_url?: string | null;
  status?: string;
  application_method?: string | null;
  resume_version_id?: string | null;
  discovered_on?: string | null;
  applied_on?: string | null;
  deadline?: string | null;
  next_action?: string | null;
  next_action_on?: string | null;
  notes?: string | null;
}

export interface OpportunityQuery {
  status?: string;
  kind?: string;
  q?: string;
  open_only?: boolean;
  applied?: boolean;
  company_id?: string;
  contact_id?: string;
  resume_version_id?: string;
  page?: number;
  page_size?: number;
}

export interface OpportunityPage extends Page<Opportunity> {
  counts: Record<string, number>;
}

/** What LinkedIn shows around a post's text. */
export interface SavedPostDetails {
  author?: string;
  author_headline?: string;
  author_url?: string;
  posted_at?: string;
  likes?: number;
  comments?: number;
  hiring?: boolean;
  partial?: boolean;
  link?: { url: string; title: string | null };
  repost?: { author: string | null; text: string; url: string | null };
}

export interface SavedPostsStatus {
  missing: number;
  ready: boolean;
  run_id: string | null;
}

export type InboxShow = "all" | "theirs" | "yours" | "never_answered";

export interface InboxThread {
  key: string;
  name: string;
  contact_id: string | null;
  headline: string | null;
  group: boolean;
  last_at: string | null;
  last_direction: "outbound" | "inbound";
  snippet: string;
  sent: number;
  received: number;
}

export interface InboxPage extends Page<InboxThread> {
  counts: Record<InboxShow, number>;
}

export interface InboxThreadDetail extends InboxThread {
  linkedin_url: string | null;
  outreach_id: string | null;
  messages: {
    id: string;
    direction: "outbound" | "inbound";
    sender: string | null;
    at: string | null;
    subject: string | null;
    body: string | null;
    has_attachments: boolean;
    source: "linkedin" | "outreach";
    channel: string;
  }[];
}

export interface SavedItem {
  id: string;
  kind: string;
  title: string | null;
  url: string | null;
  author: string | null;
  summary: string | null;
  notes: string | null;
  saved_at: string | null;
  source: "manual" | "linkedin_archive" | "research";
  contact: Ref | null;
  company: Ref | null;
  opportunity: Ref | null;
  /** A LinkedIn post's own text, and whether it was collected (null: not looked up yet). */
  body: string | null;
  content_status: "collected" | "unavailable" | null;
  media: { id: string; role: "avatar" | "image" | "link" }[];
  data: {
    post?: SavedPostDetails;
    queries?: string[];
    sources?: { title: string; url: string; about: string }[];
    possible?: { title: string; url: string; about: string }[];
    model?: string | null;
  };
  created_at: string;
}

export interface SavedItemInput {
  kind?: string;
  title?: string | null;
  url?: string | null;
  author?: string | null;
  summary?: string | null;
  notes?: string | null;
  contact_id?: string | null;
  company_id?: string | null;
  opportunity_id?: string | null;
}

export interface SavedItemQuery {
  kind?: string;
  q?: string;
  contact_id?: string;
  company_id?: string;
  opportunity_id?: string;
  unread?: boolean;
  hiring?: boolean;
  page?: number;
  page_size?: number;
}

export interface UsageTotals {
  calls: number;
  searches: number;
  failed: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost: number | null;
}

export interface AnalyticsWeek {
  week: string;
  outreach_sent: number;
  replies: number;
  linkedin_sent: number;
  linkedin_received: number;
  applications: number;
  opportunities: number;
  new_connections: number;
}

export interface Analytics {
  since: string;
  until: string;
  country: string | null;
  countries: string[];
  weeks: AnalyticsWeek[];
  totals: Omit<AnalyticsWeek, "week">;
  funnel: { status: string; label: string; count: number }[];
  kinds: { kind: string; label: string; count: number }[];
  resumes: { resume_id: string | null; name: string; applications: number; interviews: number; offers: number }[];
  purposes: { purpose: string; label: string; records: number; sent: number; replied: number; positive: number; response_rate: number | null }[];
  usage: {
    totals: UsageTotals;
    features: Record<string, UsageTotals>;
    days: { date: string; calls: number; searches: number; tokens: number }[];
    prices_set: boolean;
  };
}

export interface Evaluation {
  objective: string;
  model_version: number | null;
  ranked: number;
  judged: number;
  relevant: number;
  enough: boolean;
  min_judged: number;
  at: { k: number; judged: number; relevant: number; precision: number | null; recall: number | null; ndcg: number | null }[];
  outcomes: { top: number; reached: number; replied: number; positive: number };
  by_version: { version: number | null; judged: number; relevant: number }[];
}

// Phase 11: activities, work, the activity log and report, global search.
export interface Ref {
  id: string;
  name: string;
}

export interface Activity {
  id: string;
  kind: string;
  kind_label: string;
  title: string;
  details: string | null;
  with_name: string | null;
  direction: "outbound" | "inbound" | null;
  status: string;
  unified_status: string;
  unified_label: string;
  priority: "low" | "normal" | "high";
  due_on: string | null;
  follow_up_on: string | null;
  occurred_at: string | null;
  completed_at: string | null;
  overdue: boolean;
  contact: Ref | null;
  company: Ref | null;
  opportunity: Ref | null;
  outreach_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface ActivityInput {
  kind?: string;
  title?: string;
  details?: string | null;
  with_name?: string | null;
  direction?: "outbound" | "inbound" | null;
  status?: string | null;
  priority?: "low" | "normal" | "high";
  due_on?: string | null;
  follow_up_on?: string | null;
  occurred_at?: string | null;
  contact_id?: string | null;
  company_id?: string | null;
  opportunity_id?: string | null;
  outreach_id?: string | null;
}

export interface ActivityPage {
  items: Activity[];
  total: number;
  page: number;
  page_size: number;
}

export interface KeyLabel {
  key: string;
  label: string;
}

export interface ActivityOptions {
  kinds: KeyLabel[];
  statuses: KeyLabel[];
  unified_statuses: KeyLabel[];
  priorities: string[];
  log_sources: KeyLabel[];
  periods: KeyLabel[];
}

export interface WorkItem {
  source: string;
  id: string;
  kind: string;
  kind_label: string;
  title: string;
  status: string;
  status_label: string;
  detail_status: string;
  date: string | null;
  date_label: string | null;
  priority: string;
  contact_id: string | null;
  contact_name: string | null;
  company_id: string | null;
  company_name: string | null;
  opportunity_id: string | null;
}

export interface WorkSection {
  key: string;
  label: string;
  total: number;
  items: WorkItem[];
}

export interface Work {
  today: string;
  sections: WorkSection[];
}

export interface LogEntry {
  at: string;
  source: string;
  record_id: string;
  kind_label: string;
  title: string;
  detail: string | null;
  direction: string | null;
  status: string | null;
  status_label: string | null;
  contact_id: string | null;
  contact_name: string | null;
  company_id: string | null;
  company_name: string | null;
  opportunity_id: string | null;
}

export interface LogPage {
  items: LogEntry[];
  total: number;
  page: number;
  page_size: number;
  since: string;
  until: string;
}

export interface Contacted {
  contact_id: string | null;
  name: string;
  company: string | null;
  channel: string;
  at: string;
  purpose: string | null;
  outreach_id: string | null;
  replied: boolean;
}

export interface Applied {
  opportunity_id: string;
  title: string;
  company: string | null;
  applied_on: string | null;
  status: string;
  status_label: string;
}

export interface ActivityReport {
  period: string;
  period_label: string;
  since: string;
  until: string;
  contacted: Contacted[];
  replies: number;
  applied_in_period: Applied[];
  applied_all: Applied[];
  waiting: WorkItem[];
  overdue: WorkItem[];
  completed: LogEntry[];
  next_steps: WorkItem[];
}

export interface SearchHit {
  type: string;
  id: string;
  title: string;
  subtitle: string | null;
  snippet: string | null;
  date: string | null;
  status: string | null;
  status_label: string | null;
  contact_id: string | null;
}

export interface SearchGroup {
  type: string;
  label: string;
  total: number;
  hits: SearchHit[];
}

export interface SearchResult {
  q: string;
  interpreted_as: string | null;
  groups: SearchGroup[];
}

export interface LogMessageInput {
  contact_id: string;
  purpose?: string;
  channel: "email" | "linkedin";
  direction: "outbound" | "inbound";
  subject?: string | null;
  body: string;
  occurred_at?: string | null;
  response?: string;
  opportunity_id?: string | null;
}

// ---- Content Studio (Phase 12) ----

export type PostStatus = "idea" | "draft" | "planned" | "ready_for_review" | "approved" | "published" | "archived";

export interface ContentPost {
  id: string;
  title: string;
  body: string | null;
  category: string | null;
  category_label: string | null;
  status: PostStatus;
  status_label: string;
  planned_for: string | null;
  notes: string | null;
  published_at: string | null;
  published_url: string | null;
  revision: number;
  characters: number;
  over_limit: boolean;
  overdue: boolean;
  created_at: string;
  updated_at: string;
}

export interface ContentRevision {
  id: string;
  number: number;
  kind: "created" | "edited" | "assistant" | "restored" | "status";
  title: string;
  body: string | null;
  from_status: string | null;
  to_status: string | null;
  note: string | null;
  created_at: string;
}

export interface ContentPostDetail extends ContentPost {
  history: ContentRevision[];
}

export interface ContentPostInput {
  title?: string;
  body?: string | null;
  category?: string | null;
  status?: PostStatus;
  planned_for?: string | null;
  notes?: string | null;
  published_url?: string | null;
  published_at?: string | null;
  source?: "manual" | "assistant";
  revision_note?: string | null;
}

export interface ContentOptions {
  statuses: { key: PostStatus; label: string }[];
  categories: { key: string; label: string }[];
  limit: number;
}

export interface ContentCalendar {
  start: string;
  end: string;
  days: { day: string; posts: ContentPost[] }[];
  unscheduled: ContentPost[];
  counts: Record<PostStatus, number>;
}

export interface ContentOverview {
  next_post: ContentPost | null;
  overdue: ContentPost[];
  this_week: ContentPost[];
  week_start: string;
  week_end: string;
  published_this_month: number;
  in_review: number;
}

export interface ContentPostPage {
  items: ContentPost[];
  total: number;
  page: number;
  page_size: number;
}

export interface ContentQuery {
  status?: PostStatus[];
  category?: string[];
  q?: string;
  open_only?: boolean;
  page: number;
  page_size: number;
}

export interface ContentSuggestion {
  original: string;
  suggestion: string;
  characters: number;
  based_on_revision: number;
}

// Live updates, LinkedIn's official API and paired extensions.
export type AppEventKind = `${"publication" | "linkedin" | "import" | "activity" | "outreach" | "contact" | "content" | "extension"}.${string}`;

export interface AppEvent {
  id: number;
  kind: AppEventKind;
  payload: Record<string, unknown>;
  at: string;
}

export interface LinkedInCapability {
  key: string;
  label: string;
  available: boolean;
  reason: string | null;
  action: string | null;
}

export interface LinkedInHealth {
  configured: boolean;
  encryption_ready: boolean;
  account: {
    name: string | null;
    email: string | null;
    picture_url: string | null;
    status: "connected" | "expired" | "revoked" | "error";
    scopes: string[];
    connected_at: string;
    expires_at: string | null;
    can_refresh: boolean;
    last_checked_at: string | null;
    last_error: string | null;
  } | null;
  capabilities: LinkedInCapability[];
  publications: Record<string, number>;
  last_published_at: string | null;
  actions: string[];
  api_version: string;
}

export type PublicationStatus = "scheduled" | "publishing" | "published" | "failed" | "needs_check" | "cancelled";

export interface Publication {
  id: string;
  post_id: string;
  post_title: string | null;
  status: PublicationStatus;
  status_label: string;
  scheduled_for: string;
  next_attempt_at: string;
  attempts: number;
  commentary: string;
  published_at: string | null;
  published_url: string | null;
  linkedin_urn: string | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
}

export interface ExtensionInstallation {
  id: string;
  name: string;
  version: string | null;
  approved_at: string | null;
  last_seen_at: string | null;
  expires_at: string | null;
}

export interface PairingInfo {
  name: string;
  version: string | null;
  created_at: string;
  expires_at: string;
}
