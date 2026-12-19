import { useQuery } from "@tanstack/react-query";
import { Alert, Badge, Card, Col, Empty, List, Row, Skeleton, Space, Tag, Typography } from "antd";
import { useNavigate } from "react-router-dom";

import { api } from "../../api/client";
import type { FollowUpItem } from "../../api/types";
import { localDate } from "../../lib/dates";

const KIND_LABEL: Record<FollowUpItem["kind"], string> = {
  outreach: "Outreach",
  saved_date: "Saved date",
  needs_reply: "They wrote last",
  reply_detected: "Reply in archive",
};

function Group({ title, items, color, empty }: { title: string; items: FollowUpItem[]; color: string; empty: string }) {
  const navigate = useNavigate();
  return (
    <Card title={<Space>{title}<Badge count={items.length} showZero color={color} /></Space>} size="small">
      {items.length === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={empty} />
      ) : (
        <List
          size="small"
          dataSource={items}
          renderItem={(f) => (
            <List.Item
              style={{ cursor: "pointer" }}
              onClick={() => navigate(f.outreach_id ? `/outreach?open=${f.outreach_id}` : `/connections/${f.contact_id}`)}
            >
              <List.Item.Meta
                title={
                  <Space wrap>
                    <Typography.Text strong>{f.full_name ?? "(no name)"}</Typography.Text>
                    <Tag>{KIND_LABEL[f.kind]}</Tag>
                    {f.due_on && <Typography.Text type="secondary">{f.due_on}</Typography.Text>}
                  </Space>
                }
                description={
                  <Space direction="vertical" size={0}>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      {[f.position, f.company_name].filter(Boolean).join(" · ")}
                    </Typography.Text>
                    <Typography.Text style={{ fontSize: 13 }}>{f.note}</Typography.Text>
                  </Space>
                }
              />
            </List.Item>
          )}
        />
      )}
    </Card>
  );
}

export function FollowUpsPage() {
  const today = localDate();
  const q = useQuery({ queryKey: ["follow-ups", today], queryFn: () => api.followUps(today) });
  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <div>
        <Typography.Title level={3} style={{ marginBottom: 4 }}>
          Follow-ups
        </Typography.Title>
        <Typography.Text type="secondary">
          From your outreach, follow-up dates you saved on people, and your imported LinkedIn conversations. Nothing is sent for you.
        </Typography.Text>
      </div>
      {q.isError ? (
        <Alert type="error" showIcon message="Follow-ups couldn't be loaded." />
      ) : !q.data ? (
        <Skeleton active />
      ) : (
        <Row gutter={[16, 16]}>
          <Col xs={24} lg={12}>
            <Group title="Overdue" items={q.data.overdue} color="#cf1322" empty="Nothing overdue." />
          </Col>
          <Col xs={24} lg={12}>
            <Group title="Due today" items={q.data.today} color="#fa8c16" empty="Nothing due today." />
          </Col>
          <Col xs={24} lg={12}>
            <Group title="Replies to log" items={q.data.reply_detected} color="#52c41a" empty="No unlogged replies found in your archive." />
          </Col>
          <Col xs={24} lg={12}>
            <Group title="Next 7 days" items={q.data.upcoming} color="#1677ff" empty="Nothing in the next week." />
          </Col>
          <Col span={24}>
            <Group
              title="They wrote last (last 6 months)"
              items={q.data.needs_reply}
              color="#722ed1"
              empty="No conversations waiting on you, or no LinkedIn archive imported."
            />
          </Col>
        </Row>
      )}
    </Space>
  );
}
