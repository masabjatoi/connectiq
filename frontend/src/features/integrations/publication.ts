import type { Publication, PublicationStatus } from "../../api/types";

export const PUBLICATION_COLOR: Record<PublicationStatus, string> = {
  scheduled: "blue",
  publishing: "processing",
  published: "green",
  failed: "red",
  needs_check: "orange",
  cancelled: "default",
};

/** What you can do with a publication in each state. The server enforces the same rules. */
export function actionsFor(p: Pick<Publication, "status">): ("cancel" | "retry" | "check" | "open")[] {
  switch (p.status) {
    case "scheduled":
      return ["cancel"];
    case "failed":
      return ["retry"];
    case "needs_check":
      return ["check"];
    case "published":
      return ["open"];
    default:
      return [];
  }
}

/** Scheduled, being sent or unconfirmed: the post can't be sent again meanwhile. */
export function isActive(p: Pick<Publication, "status">): boolean {
  return p.status === "scheduled" || p.status === "publishing" || p.status === "needs_check";
}

/** Why LinkedIn sent you back without connecting, in plain words. */
export function connectProblem(reason: string | null): string {
  switch (reason) {
    case "declined":
      return "You cancelled on LinkedIn, so nothing was connected.";
    case "expired":
      return "That sign-in link was too old or already used. Connect again.";
    case "wrong_user":
      return "LinkedIn was opened from a different ConnectIQ account. Connect again from this one.";
    case "signed_out":
      return "You were signed out of ConnectIQ meanwhile. Connect again.";
    case "unreachable":
    case "rate_limited":
      return "LinkedIn couldn't be reached just now. Try again in a few minutes.";
    default:
      return "LinkedIn didn't accept the sign-in. Check the app's settings on LinkedIn's developer site, then try again.";
  }
}
