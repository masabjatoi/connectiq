import { useQuery } from "@tanstack/react-query";
import { Alert, Badge, Card, Col, Empty, List, Row, Skeleton, Space, Tag, Typography } from "antd";
import { useNavigate } from "react-router-dom";

import { api } from "../../api/client";
import type { FollowUpItem } from "../../api/types";
import { localDate } from "../../lib/dates";
import { PageHeader, SectionTitle } from "../../components/PageHeader";

const KIND_LABEL: Record<FollowUpItem["kind"], string> = {
  outreach: "Outreach",
  saved_date: "Saved date",
  needs_reply: "They wrote last",
  reply_detected: "Reply in archive",
};

function Group({ title, help, items, color = "#98a2b3", empty }: { title: string; help: string; items: FollowUpItem[]; color?: string; empty: string }) {
  const navigate = useNavigate();
  return (
    <Card
      className="section"
      title={
        <SectionTitle
          title={
            <Space>
              {title}
              <Badge count={items.length} showZero color={color} />
            </Space>
          }
          description={help}
        />
      }
      size="small"
    >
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
      <PageHeader
        path="/follow-ups"
        description="Who to get back to, from your outreach, follow-up dates you saved on people and your imported LinkedIn conversations. Nothing is sent for you."
      />
      {q.isError ? (
        <Alert type="error" showIcon message="Follow-ups couldn't be loaded." />
      ) : !q.data ? (
        <Skeleton active />
      ) : (
        <Row gutter={[16, 16]}>
          <Col xs={24} lg={12}>
            <Group title="Overdue" help="The follow-up date has passed." items={q.data.overdue} color="#b42318" empty="Nothing overdue." />
          </Col>
          <Col xs={24} lg={12}>
            <Group title="Due today" help="Get back to these people today." items={q.data.today} empty="Nothing due today." />
          </Col>
          <Col xs={24} lg={12}>
            <Group title="Replies to log" help="They replied on LinkedIn (seen in your archive) but the outreach isn't marked as replied yet." items={q.data.reply_detected} empty="No unlogged replies found in your archive." />
          </Col>
          <Col xs={24} lg={12}>
            <Group title="Next 7 days" help="Follow-ups coming up this week." items={q.data.upcoming} empty="Nothing in the next week." />
          </Col>
          <Col span={24}>
            <Group
              title="They wrote last (last 6 months)"
              help="LinkedIn conversations where the other person sent the last message: you may owe them a reply."
              items={q.data.needs_reply}
              empty="No conversations waiting on you, or no LinkedIn archive imported."
            />
          </Col>
        </Row>
      )}
    </Space>
  );
}
