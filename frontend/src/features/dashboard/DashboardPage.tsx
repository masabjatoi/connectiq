import { useQuery } from "@tanstack/react-query";
import { UploadOutlined } from "@ant-design/icons";
import { Alert, Button, Card, Col, Empty, Row, Skeleton, Space, Statistic, Table, Tag, Typography } from "antd";
import { Link, useNavigate } from "react-router-dom";

import { api } from "../../api/client";
import type { FieldName, FieldState } from "../../api/types";
import { FIELD_LABEL, STATE_COLOR, STATE_LABEL } from "../../lib/provenance";
import { ImportsSection } from "../imports/ImportsSection";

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
          <Card title="Outreach (from the details and contacts you logged)">
            <Row gutter={[16, 16]}>
              <Col span={12}><Statistic title="People contacted" value={d.outreach.people_contacted} /></Col>
              <Col span={12}><Statistic title="People who replied" value={d.outreach.people_replied} /></Col>
              <Col span={12}><Statistic title="Contacts logged" value={d.outreach.contacts_logged} /></Col>
              <Col span={12}><Statistic title="Follow-ups due" value={d.outreach.follow_ups_due} /></Col>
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
