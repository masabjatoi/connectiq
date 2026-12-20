import type { PostStatus } from "../../api/types";

// One colour per stage, from not started (grey) to out (green). Used only as a small dot.
export const STATUS_COLOR: Record<PostStatus, string> = {
  idea: "#98a2b3",
  draft: "#667085",
  planned: "#2e6fd1",
  ready_for_review: "#d68a00",
  approved: "#12a37a",
  published: "#0b7a55",
  archived: "#c5ccd4",
};

export function StatusDot({ status }: { status: PostStatus }) {
  return <span className="dot" style={{ background: STATUS_COLOR[status] }} aria-hidden />;
}
