/** The directory's filters live in the address, so a number on the overview can open exactly the people it counts. */
export const FILTER_KEYS = [
  "q",
  "segment",
  "country",
  "city",
  "industry",
  "company_stage",
  "venture_type",
  "connected",
  "founder_status",
  "role",
  "idea_kind",
  "tier",
  "research_status",
  "stage",
  "include_off_limits",
] as const;
export type FilterKey = (typeof FILTER_KEYS)[number] | "reached";

/** What to ask the server. Without a choice, only people you haven't written to yet are listed. */
export function directoryQuery(params: URLSearchParams): Record<string, string> {
  const out: Record<string, string> = {};
  for (const key of FILTER_KEYS) {
    const v = params.get(key);
    if (v) out[key] = v;
  }
  const reached = params.get("reached") ?? "false";
  if (reached !== "any") out.reached = reached;
  return out;
}

/** The address of the directory showing these people, whether or not you've written to them. */
export function directoryLink(filters: Partial<Record<FilterKey, string>> = {}): string {
  return `/founders?${new URLSearchParams({ tab: "directory", reached: "any", ...filters }).toString()}`;
}

/** The address with one filter changed, back on the first page. */
export function withFilter(params: URLSearchParams, key: FilterKey, value: string | undefined): URLSearchParams {
  const next = new URLSearchParams(params);
  if (value) next.set(key, value);
  else next.delete(key);
  next.delete("page");
  return next;
}

export function activeFilters(params: URLSearchParams): number {
  return FILTER_KEYS.filter((k) => params.get(k)).length;
}
