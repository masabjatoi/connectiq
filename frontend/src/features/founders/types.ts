import type { EnrichmentRun } from "../../api/types";

export interface Option {
  key: string;
  label: string;
}

export interface FounderOptions {
  statuses: Option[];
  roles: Option[];
  segments: Option[];
  research_statuses: Option[];
  pipeline: Option[];
  company_stages: Option[];
  venture_types: Option[];
  business_models: Option[];
  topics: Option[];
  source_types: Option[];
  idea_kinds: Option[];
  idea_statuses: Option[];
  strategies: Option[];
  tiers: Option[];
  countries: string[];
  cities: string[];
  industries: string[];
}

export type FounderStatus = "confirmed" | "claimed" | "potential" | "not_founder";
export type Reach = "not_connected" | "blocked" | "waiting" | "your_turn" | "talked" | "open";

export interface Founder {
  id: string;
  contact_id: string | null;
  company_id: string | null;
  connected: boolean;
  name: string;
  headline: string | null;
  company_name: string | null;
  profile_url: string | null;
  country: string | null;
  city: string | null;
  segment: string;
  connected_on: string | null;
  status: FounderStatus;
  status_reason: string | null;
  role: string;
  website: string | null;
  industry: string | null;
  industry_checked: boolean;
  venture_type: string | null;
  company_stage: string | null;
  business_model: string | null;
  research_status: "none" | "queued" | "done" | "insufficient";
  researched_at: string | null;
  stage: string;
  off_limits_reason: string | null;
  next_action: string | null;
  next_action_on: string | null;
  score: number;
  opportunity_score: number;
  relationship_score: number;
  tier: number | null;
  reached: boolean;
  reach: Reach;
  reach_note: string;
  summary: string | null;
  best_idea: string | null;
}

export interface FindingInput {
  topic: string;
  statement: string;
  kind: "fact" | "inference";
  confidence: "high" | "medium" | "low";
  source_url?: string | null;
  source_type?: string | null;
  excerpt?: string | null;
  happened_on?: string | null;
}

export interface Finding extends FindingInput {
  id: string;
  accessed_on: string;
  actor: string;
}

export interface IdeaInput {
  kind: string;
  title: string;
  what: string;
  why_it_matters?: string | null;
  evidence?: string | null;
  finding_ids: string[];
  skills?: string | null;
  founder_gain?: string | null;
  my_gain?: string | null;
  experiment?: string | null;
  why_they_care?: string | null;
  difficulty: "low" | "medium" | "high";
  effort_hours?: number | null;
  value_fit: number;
  skill_fit: number;
  status: string;
}

export interface Idea extends IdeaInput {
  id: string;
  actor: string;
}

export interface PlanInput {
  strategy?: string | null;
  reason?: string | null;
  connection_note?: string | null;
  first_message?: string | null;
  public_engagement?: string | null;
  contribution?: string | null;
  proposal?: string | null;
  follow_up?: string | null;
}

export interface Plan extends PlanInput {
  actor: string | null;
  updated_at: string | null;
  note_problems: string[];
  message_problems: string[];
}

export interface HistoryItem {
  at: string;
  what: string;
  who: string;
}

export interface FounderDetail extends Founder {
  notes: string | null;
  findings: Finding[];
  ideas: Idea[];
  plan: Plan;
  score_detail: { key: string; label: string; points: number; max: number; why: string }[];
  missing_topics: string[];
  engagements: { id: string; what: string; details: string | null; on: string | null }[];
  outreach: { id: string; purpose: string; status: string; last_contacted_at: string | null; last_response_at: string | null }[];
  history: HistoryItem[];
}

export interface FounderSummary {
  total: number;
  confirmed: number;
  claimed: number;
  potential: number;
  startups: number;
  pakistan: number;
  england: number;
  connections: number;
  discoveries: number;
  not_reached: number;
  companies_researched: number;
  with_opportunity: number;
  ideas_ready: number;
  insufficient: number;
  due: number;
  by_stage: Record<string, number>;
  by_segment: Record<string, number>;
  by_tier: Record<string, number>;
  ai_ready: boolean;
  web_ready: boolean;
}

export interface WeeklyItem {
  founder: Founder;
  kind: "reply" | "due" | "engage" | "research";
  why: string;
  company: string | null;
  opportunity: string | null;
  contribution: string | null;
  missing: string[];
  strategy: string | null;
  first_action: string;
  effort_hours: number;
  next_on: string;
}

export interface Weekly {
  week_of: string;
  hours: number;
  planned_hours: number;
  items: WeeklyItem[];
  left_out: number;
}

export interface FounderSettings {
  offer: string | null;
  hours_per_week: number;
  avoid_companies: string[];
}

export interface ResearchInput {
  founder_ids?: string[];
  segment?: string;
  limit?: number;
  mode?: "research" | "ideas";
  redo?: boolean;
}

export interface ResearchEstimate {
  founders: number;
  searches: number;
  model_calls: number;
  ai_ready: boolean;
  web_ready: boolean;
}

export type FounderRun = Omit<EnrichmentRun, "kind"> & { kind: "founder_research" | "founder_discovery" };

export interface ActivityItem extends HistoryItem {
  founder_id: string | null;
  name: string | null;
}

export type FounderInput = Partial<
  Pick<
    Founder,
    "contact_id" | "name" | "headline" | "company_name" | "profile_url" | "website" | "country" | "city" | "industry" | "role" | "venture_type"
  >
>;

export type FounderUpdate = FounderInput & {
  status?: FounderStatus;
  stage?: string;
  company_stage?: string | null;
  business_model?: string | null;
  off_limits_reason?: string | null;
  next_action?: string | null;
  next_action_on?: string | null;
  notes?: string | null;
};
