import type { AppEvent, State } from "./types";

export interface Notice {
  title: string;
  message: string;
  /** Where in ConnectIQ a click takes you. */
  path: string;
}

/** Only what needs you, or what you're waiting for. */
export function noticeFor(e: AppEvent): Notice | null {
  const title = typeof e.payload.title === "string" ? e.payload.title : "Your post";
  const path = typeof e.payload.post_id === "string" ? `/content?open=${encodeURIComponent(e.payload.post_id)}` : "/integrations";
  switch (e.kind) {
    case "publication.published":
      return { title: "Published on LinkedIn", message: title, path };
    case "publication.failed":
      return { title: "A post wasn't published", message: title, path };
    case "publication.needs_check":
      return { title: "Check a post on LinkedIn", message: `${title}: LinkedIn didn't confirm it.`, path };
    case "linkedin.expired":
      return { title: "Reconnect LinkedIn", message: "Scheduled posts can't go out until you do.", path: "/integrations" };
    default:
      return null;
  }
}

/** The number on the toolbar button: things to do now. "!" when it isn't connected but was. */
export function badgeFor(state: State): string {
  if (state.kind === "connected") {
    const n = state.summary.overdue + state.summary.due_today + state.summary.publishing_attention;
    return n === 0 ? "" : n > 99 ? "99+" : String(n);
  }
  return state.kind === "unreachable" || (state.kind === "disconnected" && state.ended) ? "!" : "";
}
