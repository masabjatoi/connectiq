import { Typography } from "antd";

import type { HistoryMessage } from "../../api/types";
import { showDateTime } from "../../lib/dates";

/** One message: yours on the right, theirs on the left. */
export function Bubble({ m, note }: { m: Omit<HistoryMessage, "id">; note?: string }) {
  const mine = m.direction === "outbound";
  return (
    <div className={`bubble-row${mine ? " is-mine" : ""}`}>
      <div className="bubble">
        <div className="bubble-meta">
          {[mine ? "You" : (m.sender_name ?? "Them"), m.sent_at ? showDateTime(m.sent_at) : "date unknown", m.has_attachments ? "attachment" : null, note]
            .filter(Boolean)
            .join(" · ")}
        </div>
        {m.subject && <Typography.Text strong>{m.subject}</Typography.Text>}
        <div className="bubble-text">{m.body ?? <Typography.Text type="secondary">(no text)</Typography.Text>}</div>
      </div>
    </div>
  );
}
