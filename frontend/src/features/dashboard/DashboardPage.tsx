import { useQuery } from "@tanstack/react-query";
import { UploadOutlined } from "@ant-design/icons";
import { Alert, Button, Card, Col, Empty, Row, Skeleton, Space, Statistic, Table, Tag, Typography } from "antd";
import { Link, useNavigate } from "react-router-dom";

import { api } from "../../api/client";
import type { FieldName, FieldState } from "../../api/types";
import { FIELD_LABEL, STATE_COLOR, STATE_LABEL } from "../../lib/provenance";
import { ImportsSection } from "../imports/ImportsSection";
import { count } from "../../lib/plural";

const STATES: FieldState[] = ["manually_verified", "verified", "unverified", "inferred", "conflicting", "unknown"];

export function DashboardPage() {
  const navigate = useNavigate();
  const board = useQuery({ queryKey: ["dashboard"], queryFn: api.dashboard });

  if (board.isPending) return <Skeleton active />;
  if (board.isError) return <Alert type="error" showIcon message="The dashboard couldn't be loaded." description={board.error.message} />;
  const d = board.data;
  if (d.network.contacts === 0) {
    return (
      <Space direction="vertical" size="large" style={{ width: "100%" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Dashboard
        </Typography.Title>
        <Alert
          type="info"
          showIcon
          message="No connections yet"
          description="Import the archive LinkedIn sends you (it includes your connections and messages), or just your connections CSV."
        />
        <ImportsSection />
      </Space>
    );
  }
  const n = d.network;
  const go = (params: Record<string, string>) => navigate(`/connections?${new URLSearchParams(params).toString()}`);

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Dashboard
        </Typography.Title>
        <Link to="?import=archive">
          <Button icon={<UploadOutlined />}>Import data</Button>
        </Link>
      </Space>

      <Card title="Network">
        <Row gutter={[16, 16]}>
          <Col xs={12} md={6}><Statistic title="Connections" value={n.contacts} /></Col>
          <Col xs={12} md={6}><Statistic title="In your latest export" value={n.in_latest_import} /></Col>
          <Col xs={12} md={6}><Statistic title="New in your latest export" value={n.new_in_latest_import} /></Col>
          <Col xs={12} md={6}><Statistic title="Companies" value={n.companies} /></Col>
          <Col xs={12} md={6}><Statistic title="With an email" value={n.with_email} /></Col>
          <Col xs={12} md={6}><Statistic title="With a known country" value={n.with_country} /></Col>
          <Col xs={12} md={6}><Statistic title="With details you entered" value={n.with_your_details} /></Col>
          <Col xs={12} md={6}>
            <Statistic title="With conflicting information" value={n.with_conflicts} valueStyle={n.with_conflicts ? { color: "#cf1322" } : undefined} />
          </Col>
        </Row>
      </Card>

      <Card title="What is known, and how sure it is" extra={<Typography.Text type="secondary">Click a number to see those people</Typography.Text>}>
        <Table
          size="small"
          pagination={false}
          rowKey="field"
          scroll={{ x: true }}
          dataSource={(Object.keys(FIELD_LABEL) as FieldName[]).map((field) => ({ field, ...d.field_states[field] }))}
          columns={[
            { title: "Field", dataIndex: "field", render: (f: FieldName) => FIELD_LABEL[f] },
            ...STATES.map((s) => ({
              title: <Tag color={STATE_COLOR[s]}>{STATE_LABEL[s]}</Tag>,
              dataIndex: s,
              align: "right" as const,
              render: (value: number, record: { field: FieldName }) =>
                value ? <a onClick={() => go({ field: record.field, state: s })}>{value}</a> : <Typography.Text type="secondary">0</Typography.Text>,
            })),
          ]}
        />
      </Card>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Card title="Outreach" extra={<Link to="/outreach">Outreach CRM</Link>}>
            <Row gutter={[16, 16]}>
              <Col span={12}><Statistic title="Open outreach" value={d.outreach.outreach_open} /></Col>
              <Col span={12}><Statistic title="Messages you sent" value={d.outreach.outreach_messages_sent} /></Col>
              <Col span={12}><Statistic title="Replies received" value={d.outreach.outreach_replies} /></Col>
              <Col span={12}>
                <Statistic
                  title="Response rate"
                  value={d.outreach.response_rate === null ? "–" : `${Math.round(d.outreach.response_rate * 100)}%`}
                />
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  {d.outreach.outreach_people_replied} of {count(d.outreach.outreach_people_contacted, "person", "people")}
                </Typography.Text>
              </Col>
              <Col span={12}>
                <Statistic
                  title="Follow-ups due"
                  value={d.outreach.outreach_follow_ups_due + d.outreach.follow_ups_due}
                  valueStyle={d.outreach.follow_ups_overdue ? { color: "#cf1322" } : undefined}
                />
                <Link to="/follow-ups">{d.outreach.follow_ups_overdue ? `${d.outreach.follow_ups_overdue} overdue` : "Follow-ups"}</Link>
              </Col>
              <Col span={12}><Statistic title="Drafts to approve" value={d.outreach.drafts_awaiting_approval} /></Col>
              <Col span={12}><Statistic title="Meetings scheduled" value={d.outreach.meetings_scheduled} /></Col>
              <Col span={12}><Statistic title="Opportunities found" value={d.outreach.opportunities_identified} /></Col>
              <Col span={24}>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  Contact history (outreach and entries you add): {count(d.outreach.contacts_logged, "entry", "entries")}, {count(d.outreach.people_contacted, "person", "people")} contacted, {d.outreach.people_replied} replied.
                </Typography.Text>
              </Col>
            </Row>
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card
            title="LinkedIn messages"
            extra={<Link to="?import=archive">{d.messages.conversations ? "Archive imports" : "Import your archive"}</Link>}
          >
            {d.messages.conversations ? (
              <Row gutter={[16, 16]}>
                <Col span={12}><Statistic title="Messages sent" value={d.messages.messages_sent} /></Col>
                <Col span={12}><Statistic title="Messages received" value={d.messages.messages_received} /></Col>
                <Col span={12}>
                  <Statistic title="People messaged" value={d.messages.people_messaged} />
                  <a onClick={() => go({ has_messages: "true" })}>Show them</a>
                </Col>
                <Col span={12}>
                  <Statistic title="People who replied" value={d.messages.people_who_replied} />
                  <a onClick={() => go({ replied: "true" })}>Show them</a>
                </Col>
                <Col span={12}><Statistic title="Invitations sent" value={d.messages.invitations_sent} /></Col>
                <Col span={12}><Statistic title="Invitations received" value={d.messages.invitations_received} /></Col>
              </Row>
            ) : (
              <Empty description="No archive imported yet" />
            )}
            {d.messages.to_review > 0 && (
              <Alert
                style={{ marginTop: 12 }}
                type="info"
                showIcon
                message={<Link to="?import=review">{d.messages.to_review} people from your conversations are waiting for review</Link>}
              />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title="Applications" extra={<Link to="/opportunities">Opportunities</Link>}>
            {d.career.opportunities ? (
              <Row gutter={[16, 16]}>
                <Col span={12}><Statistic title="Open" value={d.career.open} /></Col>
                <Col span={12}>
                  <Statistic title="Applications" value={d.career.applications} />
                  <Link to="/opportunities?applied=1">Show them</Link>
                </Col>
                <Col span={12}><Statistic title="Interviewing" value={d.career.interviewing} /></Col>
                <Col span={12}><Statistic title="Offers" value={d.career.offers} /></Col>
                <Col span={12}>
                  <Statistic
                    title="Next actions due"
                    value={d.career.next_actions_due}
                    valueStyle={d.career.next_actions_due ? { color: "#cf1322" } : undefined}
                  />
                </Col>
                <Col span={12}><Statistic title="Referrals" value={d.career.referrals} /></Col>
                <Col span={24}>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    Open freelance, contract and consulting leads: {d.career.freelance_leads}. Open collaborations: {d.career.collaborations}.
                  </Typography.Text>
                </Col>
              </Row>
            ) : (
              <Empty description="No opportunities yet. Add one, or import your LinkedIn archive to bring in your job applications." />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title="Research and saved posts" extra={<Link to="/saved-posts">Saved posts</Link>}>
            <Row gutter={[16, 16]}>
              <Col span={12}><Statistic title="Saved posts" value={d.research.saved_posts} /></Col>
              <Col span={12}><Statistic title="Saved, no notes yet" value={d.research.saved_unread} /></Col>
              <Col span={12}><Statistic title="Research notes" value={d.research.research_notes} /></Col>
              <Col span={12}><Statistic title="Companies with research" value={d.research.companies_researched} /></Col>
              <Col span={24}>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  Last 30 days: {d.research.ai_calls_30d} AI calls, {d.research.searches_30d} web searches, {d.research.tokens_30d.toLocaleString()} tokens
                  {d.research.estimated_cost_30d === null ? "" : `, about $${d.research.estimated_cost_30d.toFixed(2)}`}.{" "}
                  <Link to="/analytics">Analytics</Link>
                </Typography.Text>
              </Col>
            </Row>
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title="Latest import" extra={<Link to="?import=history">All imports</Link>}>
            {d.latest_import ? (
              <Space direction="vertical">
                <Typography.Text strong>{d.latest_import.source_filename ?? "Connections file"}</Typography.Text>
                <Typography.Text type="secondary">
                  {d.latest_import.uploaded_at ? new Date(d.latest_import.uploaded_at).toLocaleString() : ""}
                </Typography.Text>
                <Space wrap>
                  <Tag>{d.latest_import.rows} rows</Tag>
                  <Tag color="blue">{d.latest_import.contacts_new} new people</Tag>
                  <Tag>{d.latest_import.contacts_existing} already known</Tag>
                  {d.latest_import.rows_unlinked > 0 && <Tag color="orange">{d.latest_import.rows_unlinked} rows without a profile URL</Tag>}
                </Space>
                {n.not_in_latest_import > 0 && (
                  <a onClick={() => go({ in_latest_import: "false" })}>{n.not_in_latest_import} people are not in this export</a>
                )}
              </Space>
            ) : (
              <Empty description="No import yet" />
            )}
          </Card>
        </Col>
      </Row>

      <ImportsSection />
    </Space>
  );
}
