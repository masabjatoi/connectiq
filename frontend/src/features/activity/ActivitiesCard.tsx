import { MailOutlined, PlusOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Button, Card, Empty, List, Space, Tag, Typography } from "antd";
import { useState } from "react";

import { api } from "../../api/client";
import type { Activity, Ref } from "../../api/types";
import { localDate } from "../../lib/dates";
import { ActivityForm } from "./ActivityForm";
import { LogMessageForm } from "./LogMessageForm";
import { STATUS_COLOR } from "./links";

/** Tasks, notes, calls and meetings for one person or company, with quick add. */
export function ActivitiesCard({ contact, company }: { contact?: Ref; company?: Ref }) {
  const today = localDate();
  const [adding, setAdding] = useState<string | null>(null);
  const [logging, setLogging] = useState(false);
  const [editing, setEditing] = useState<Activity | null>(null);
  const list = useQuery({
    queryKey: ["activities", "record", contact?.id, company?.id],
    queryFn: () => api.activities(today, { contact_id: contact?.id, company_id: company?.id, page_size: 20 }),
  });
  const items = list.data?.items ?? [];
  return (
    <Card
      size="small"
      title="Activities and notes"
      extra={
        <Space size={4}>
          {contact && (
            <Button size="small" icon={<MailOutlined />} onClick={() => setLogging(true)}>
              Log message
            </Button>
          )}
          <Button size="small" onClick={() => setAdding("note")}>
            Note
          </Button>
          <Button size="small" icon={<PlusOutlined />} onClick={() => setAdding("task")}>
            Task
          </Button>
        </Space>
      }
    >
      {items.length === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={list.isPending ? "Loading" : "Nothing recorded yet"} />
      ) : (
        <List
          size="small"
          dataSource={items}
          renderItem={(a) => (
            <List.Item style={{ cursor: "pointer" }} onClick={() => setEditing(a)}>
              <List.Item.Meta
                title={
                  <Space wrap size={4}>
                    <Typography.Text>{a.title}</Typography.Text>
                    <Tag>{a.kind_label}</Tag>
                    <Tag color={a.overdue ? "red" : STATUS_COLOR[a.unified_status]}>{a.overdue ? "Overdue" : a.unified_label}</Tag>
                  </Space>
                }
                description={
                  <Space direction="vertical" size={0} style={{ fontSize: 12 }}>
                    <Typography.Text type="secondary">
                      {[a.due_on && `due ${a.due_on}`, a.follow_up_on && `follow up ${a.follow_up_on}`, new Date(a.occurred_at ?? a.created_at).toLocaleDateString()]
                        .filter(Boolean)
                        .join(" · ")}
                    </Typography.Text>
                    {a.details && <Typography.Paragraph ellipsis={{ rows: 2 }} style={{ margin: 0 }}>{a.details}</Typography.Paragraph>}
                  </Space>
                }
              />
            </List.Item>
          )}
        />
      )}
      <ActivityForm open={!!adding} onClose={() => setAdding(null)} preset={{ kind: adding ?? "task", contact: contact ?? null, company: company ?? null }} />
      <ActivityForm open={!!editing} activity={editing} onClose={() => setEditing(null)} />
      {contact && <LogMessageForm open={logging} onClose={() => setLogging(false)} contact={contact} />}
    </Card>
  );
}
