/** Where each kind of record opens. One place, so work items, the log and search agree. */
export function recordLink(type: string, id: string, contactId?: string | null): string {
  switch (type) {
    case "contact":
      return `/connections/${id}`;
    case "company":
      return `/companies/${id}`;
    case "outreach":
    case "message":
      return `/outreach?open=${id}`;
    case "opportunity":
    case "applied":
    case "found":
    case "stage":
      return `/opportunities?open=${id}`;
    case "saved":
      return "/saved-posts";
    case "post":
      return `/content?open=${id}`;
    case "history":
      return contactId ? `/connections/${contactId}` : "/connections";
    case "activity":
    default:
      return `/analytics?tab=history&open=${id}`;
  }
}

export const PRIORITY_COLOR: Record<string, string> = { high: "red", normal: "default", low: "default" };

export const STATUS_COLOR: Record<string, string> = {
  planned: "default",
  in_progress: "blue",
  waiting: "gold",
  follow_up_due: "orange",
  completed: "green",
  rejected: "red",
  archived: "default",
};
