import { useQuery } from "@tanstack/react-query";
import { Card, Collapse, Empty, Space, Tag, Typography } from "antd";

import { api } from "../../api/client";
import type { HistoryMessage } from "../../api/types";
import { SectionTitle } from "../../components/PageHeader";

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "date unknown");

function Bubble({ m }: { m: HistoryMessage }) {
  const mine = m.direction === "outbound";
  return (
    <div style={{ display: "flex", justifyContent: mine ? "flex-end" : "flex-start" }}>
      <div style={{ maxWidth: "85%", background: mine ? "#eef5ff" : "#fafafa", border: "1px solid #f0f0f0", borderRadius: 8, padding: "6px 10px" }}>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {mine ? "You" : (m.sender_name ?? "Them")} · {when(m.sent_at)}
          {m.has_attachments ? " · attachment" : ""}
        </Typography.Text>
        {m.subject && (
          <div>
            <Typography.Text strong>{m.subject}</Typography.Text>
          </div>
        )}
        <div style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{m.body ?? <Typography.Text type="secondary">(no text)</Typography.Text>}</div>
      </div>
    </div>
  );
}

/** Messages and invitations with this person, from an imported LinkedIn archive. */
export function ConversationsCard({ contactId }: { contactId: string }) {
  const history = useQuery({ queryKey: ["contact", contactId, "history"], queryFn: () => api.contactHistory(contactId) });
  const h = history.data;
  return (
    <Card size="small" className="section" title={<SectionTitle title={"LinkedIn messages"} description="Your conversations with this person, from your imported LinkedIn archive." />} loading={history.isPending}>
      {!h || (h.conversations.length === 0 && h.invitations.length === 0) ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No imported messages with this person. Import your LinkedIn archive in Settings." />
      ) : (
        <Space direction="vertical" style={{ width: "100%" }}>
          <Space wrap>
            <Tag>{h.messages_sent} sent</Tag>
            <Tag color={h.messages_received ? "green" : undefined}>{h.messages_received} received</Tag>
            {h.last_message_at && <Typography.Text type="secondary">Last message {new Date(h.last_message_at).toLocaleDateString()}</Typography.Text>}
            {h.last_reply_at && <Typography.Text type="secondary">· last reply {new Date(h.last_reply_at).toLocaleDateString()}</Typography.Text>}
          </Space>
          {h.conversations.length > 0 && (
            <Collapse
              size="small"
              defaultActiveKey={h.conversations.length === 1 ? h.conversations.map((c) => c.id) : []}
              items={h.conversations.map((c) => ({
                key: c.id,
                label: `${c.title ?? "Conversation"} · ${c.message_count} message${c.message_count === 1 ? "" : "s"}${c.last_message_at ? ` · ${new Date(c.last_message_at).toLocaleDateString()}` : ""}`,
                children: (
                  <Space direction="vertical" style={{ width: "100%" }}>
                    {c.messages.map((m) => (
                      <Bubble key={m.id} m={m} />
                    ))}
                  </Space>
                ),
              }))}
            />
          )}
          {h.invitations.map((i) => (
            <Typography.Text key={i.id} type="secondary">
              {i.direction === "outgoing" ? "You sent an invitation" : "They sent you an invitation"}
              {i.sent_at ? ` on ${new Date(i.sent_at).toLocaleDateString()}` : ""}
              {i.message ? `: “${i.message}”` : ""}
            </Typography.Text>
          ))}
        </Space>
      )}
    </Card>
  );
}
