import { useQuery } from "@tanstack/react-query";
import { Card, Collapse, Empty, Space, Tag, Typography } from "antd";

import { api } from "../../api/client";
import { SectionTitle } from "../../components/PageHeader";
import { showDate } from "../../lib/dates";
import { Bubble } from "./Bubble";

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
            {h.last_message_at && <Typography.Text type="secondary">Last message {showDate(h.last_message_at)}</Typography.Text>}
            {h.last_reply_at && <Typography.Text type="secondary">· last reply {showDate(h.last_reply_at)}</Typography.Text>}
          </Space>
          {h.conversations.length > 0 && (
            <Collapse
              size="small"
              defaultActiveKey={h.conversations.length === 1 ? h.conversations.map((c) => c.id) : []}
              items={h.conversations.map((c) => ({
                key: c.id,
                label: `${c.title ?? "Conversation"} · ${c.message_count} message${c.message_count === 1 ? "" : "s"}${c.last_message_at ? ` · ${showDate(c.last_message_at)}` : ""}`,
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
              {i.sent_at ? ` on ${showDate(i.sent_at)}` : ""}
              {i.message ? `: “${i.message}”` : ""}
            </Typography.Text>
          ))}
        </Space>
      )}
    </Card>
  );
}
