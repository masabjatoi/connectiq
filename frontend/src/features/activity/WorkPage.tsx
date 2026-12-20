import { CheckOutlined, MailOutlined, PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Badge, Button, Card, Col, Empty, List, Row, Skeleton, Space, Tag, Tooltip, Typography } from "antd";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { api } from "../../api/client";
import type { WorkItem, WorkSection } from "../../api/types";
import { localDate } from "../../lib/dates";
import { ActivityForm } from "./ActivityForm";
import { LogMessageForm } from "./LogMessageForm";
import { PRIORITY_COLOR, STATUS_COLOR, recordLink } from "./links";
import { PageHeader, SectionTitle } from "../../components/PageHeader";

// Only overdue is red; every other count is a quiet grey.
const SECTION_COLOR: Record<string, string> = { overdue: "#b42318" };
const SECTION_HELP: Record<string, string> = {
  overdue: "Their date has passed. Do them, move the date or close them.",
  today: "Due today.",
  upcoming: "Coming up in the next days.",
  in_progress: "Started and not finished, with no date.",
  waiting: "Waiting on someone else: a reply, a decision.",
  planned: "Planned, with no date yet.",
};

function Item({ item, onEdit }: { item: WorkItem; onEdit: (id: string) => void }) {
  const navigate = useNavigate();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const today = localDate();
  const done = useMutation({
    mutationFn: () => api.updateActivity(today, item.id, { status: "completed" }),
    onSuccess: () => {
      message.success("Marked done");
      for (const k of ["work", "activities", "activity-log", "activity-report"]) void qc.invalidateQueries({ queryKey: [k] });
    },
  });
  const open = () => (item.source === "activity" ? onEdit(item.id) : navigate(recordLink(item.source, item.id, item.contact_id)));
  return (
    <List.Item
      actions={
        item.source === "activity"
          ? [
              <Tooltip title="Mark done" key="done">
                <Button size="small" type="text" icon={<CheckOutlined />} loading={done.isPending} onClick={() => done.mutate()} />
              </Tooltip>,
            ]
          : undefined
      }
    >
      <List.Item.Meta
        title={
          <Space wrap size={4}>
            <Typography.Link onClick={open}>{item.title}</Typography.Link>
            <Tag>{item.kind_label}</Tag>
            {item.priority === "high" && <Tag color={PRIORITY_COLOR.high}>High</Tag>}
          </Space>
        }
        description={
          <Space wrap size={8} style={{ fontSize: 12 }}>
            <Tag color={STATUS_COLOR[item.status]}>{item.status_label}</Tag>
            {item.date_label && <Typography.Text type="secondary">{item.date_label}</Typography.Text>}
            {item.contact_id && item.contact_name && (
              <Typography.Link onClick={() => navigate(`/connections/${item.contact_id}`)}>{item.contact_name}</Typography.Link>
            )}
            {item.company_id && item.company_name && (
              <Typography.Link type="secondary" onClick={() => navigate(`/companies/${item.company_id}`)}>
                {item.company_name}
              </Typography.Link>
            )}
          </Space>
        }
      />
    </List.Item>
  );
}

function Section({ s, onEdit }: { s: WorkSection; onEdit: (id: string) => void }) {
  return (
    <Card
      size="small"
      className="section"
      title={
        <SectionTitle
          title={
            <Space>
              {s.label}
              <Badge count={s.total} showZero overflowCount={999} color={SECTION_COLOR[s.key] ?? "#98a2b3"} />
            </Space>
          }
          description={SECTION_HELP[s.key]}
        />
      }
    >
      {s.items.length === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Nothing here" />
      ) : (
        <List size="small" dataSource={s.items} renderItem={(i) => <Item item={i} onEdit={onEdit} />} />
      )}
      {s.total > s.items.length && (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          Showing {s.items.length} of {s.total}
        </Typography.Text>
      )}
    </Card>
  );
}

/** Everything open across tasks, outreach and opportunities: overdue first, then today, then the rest. */
export function WorkPage() {
  const today = localDate();
  const [adding, setAdding] = useState(false);
  const [logging, setLogging] = useState(false);
  const [editId, setEditId] = useState<string | null>(null);
  const work = useQuery({ queryKey: ["work", today], queryFn: () => api.work(today) });
  const one = useQuery({
    queryKey: ["activity-one", editId],
    queryFn: () => api.activity(today, editId!),
    enabled: !!editId,
  });

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <PageHeader
        path="/work"
        extra={
          <>
            <Button icon={<MailOutlined />} onClick={() => setLogging(true)}>
              Log an email or DM
            </Button>
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setAdding(true)}>
              Add a task
            </Button>
          </>
        }
      />
      {work.isPending ? (
        <Skeleton active />
      ) : work.isError ? (
        <Alert type="error" showIcon message="Your work couldn't be loaded." />
      ) : (
        <Row gutter={[16, 16]}>
          {work.data.sections.map((s) => (
            <Col xs={24} lg={12} key={s.key}>
              <Section s={s} onEdit={setEditId} />
            </Col>
          ))}
        </Row>
      )}
      <ActivityForm open={adding} onClose={() => setAdding(false)} />
      <ActivityForm open={!!editId && !!one.data} activity={one.data ?? null} onClose={() => setEditId(null)} />
      <LogMessageForm open={logging} onClose={() => setLogging(false)} />
    </Space>
  );
}
