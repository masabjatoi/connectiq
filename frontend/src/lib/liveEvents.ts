import type { AppEvent, AppEventKind } from "../api/types";

/** What each kind of change makes out of date on screen: the first part of the query keys to load again. */
const STALE: Record<string, string[]> = {
  publication: ["content", "content-post", "publications", "linkedin"],
  linkedin: ["linkedin"],
  import: [
    "inbox",
    "saved-items",
    "import-batches",
    "archive-imports",
    "dashboard",
    "contacts",
    "contact-facets",
    "company-list",
    "match-reviews",
    "enrichment-status",
    "profile-estimate",
    "enrichment-estimate",
    "founders",
  ],
  activity: ["activities", "activity-one", "activity-log", "activity-report", "work", "dashboard", "contact"],
  outreach: ["outreach", "contact-outreach", "inbox", "work", "dashboard", "contact", "founders"],
  contact: ["contacts", "contact", "contact-facets"],
  content: ["content", "content-post", "publications"],
  extension: ["extension-installations"],
};

export function staleKeys(kind: AppEventKind): string[] {
  return STALE[kind.split(".")[0] ?? ""] ?? [];
}

export interface Notice {
  type: "success" | "warning" | "error";
  title: string;
  text: string;
  to?: string;
}

/** Only changes that need you, or that you're waiting for, interrupt. Everything else just refreshes the page. */
export function noticeFor(e: AppEvent): Notice | null {
  const title = typeof e.payload.title === "string" ? e.payload.title : "Your post";
  const post = typeof e.payload.post_id === "string" ? `/content?open=${e.payload.post_id}` : "/integrations";
  switch (e.kind) {
    case "publication.published":
      return { type: "success", title: "Published on LinkedIn", text: title, to: post };
    case "publication.failed":
      return { type: "error", title: "A post wasn't published", text: title, to: post };
    case "publication.needs_check":
      return { type: "warning", title: "Check a post on LinkedIn", text: `${title}: LinkedIn didn't confirm it.`, to: post };
    case "linkedin.expired":
      return { type: "warning", title: "Reconnect LinkedIn", text: "Scheduled posts can't go out until you do.", to: "/integrations" };
    case "import.failed":
      return { type: "error", title: "An import failed", text: "Open Imports to see why.", to: "/settings?tab=imports" };
    default:
      return null;
  }
}

/** One message from the stream, or null if it isn't one we can read. */
export function parseEvent(data: string): AppEvent | null {
  try {
    const e = JSON.parse(data) as Partial<AppEvent>;
    return typeof e.id === "number" && typeof e.kind === "string" ? ({ payload: {}, ...e } as AppEvent) : null;
  } catch {
    return null;
  }
}
