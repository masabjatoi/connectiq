import { PlusOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Card, Col, DatePicker, Empty, Input, List, Row, Segmented, Select, Skeleton, Space, Statistic, Table, Tabs, Tag, Typography } from "antd";
import type { Dayjs } from "dayjs";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { api } from "../../api/client";
import type { Applied, LogEntry, WorkItem } from "../../api/types";
import { localDate } from "../../lib/dates";
import { useDebounced } from "../../lib/useDebounced";
import { ActivityForm } from "./ActivityForm";
import { STATUS_COLOR, recordLink } from "./links";
import { count } from "../../lib/plural";
import { PageHeader, SectionTitle } from "../../components/PageHeader";

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

function Items({ items, empty }: { items: WorkItem[]; empty: string }) {
  if (!items.length) return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={empty} />;
  return (
    <List
      size="small"
      dataSource={items}
      renderItem={(i) => (
        <List.Item>
          <Space wrap size={6}>
            <Link to={recordLink(i.source, i.id, i.contact_id)}>{i.title}</Link>
            <Tag>{i.kind_label}</Tag>
            <Tag color={STATUS_COLOR[i.status]}>{i.status_label}</Tag>
            {i.date_label && <Typography.Text type="secondary">{i.date_label}</Typography.Text>}
            {i.contact_name && <Typography.Text type="secondary">{i.contact_name}</Typography.Text>}
          </Space>
        </List.Item>
      )}
    />
  );
}

function AppliedList({ items, empty }: { items: Applied[]; empty: string }) {
  if (!items.length) return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={empty} />;
  return (
    <List
      size="small"
      dataSource={items}
      renderItem={(a) => (
        <List.Item>
          <Space wrap size={6}>
            <Link to={`/opportunities?open=${a.opportunity_id}`}>{a.title}</Link>
            {a.company && <Typography.Text type="secondary">{a.company}</Typography.Text>}
            <Tag>{a.status_label}</Tag>
            {a.applied_on && <Typography.Text type="secondary">applied {a.applied_on}</Typography.Text>}
          </Space>
        </List.Item>
      )}
    />
  );
}

/** "Who did I contact this week? Where am I waiting? What's overdue? What did I finish?" */
function Report() {
  const today = localDate();
  const options = useQuery({ queryKey: ["activity-options"], queryFn: api.activityOptions, staleTime: Infinity });
  const [period, setPeriod] = useState("this_week");
  const r = useQuery({ queryKey: ["activity-report", today, period], queryFn: () => api.activityReport(today, period) });
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Segmented value={period} onChange={(v) => setPeriod(String(v))} options={(options.data?.periods ?? []).map((p) => ({ value: p.key, label: p.label.charAt(0).toUpperCase() + p.label.slice(1) }))} />
      {r.isPending ? (
        <Skeleton active />
      ) : r.isError ? (
        <Alert type="error" showIcon message="The report couldn't be loaded." />
      ) : (
        <>
          <Row gutter={[16, 16]}>
            <Col xs={12} md={6}>
              <Card size="small">
                <Statistic title={`People contacted ${r.data.period_label.toLowerCase()}`} value={r.data.contacted.length} />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card size="small">
                <Statistic title="Replies" value={r.data.replies} />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card size="small">
                <Statistic title="Applications sent" value={r.data.applied_in_period.length} />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card size="small">
                <Statistic title="Overdue" value={r.data.overdue.length} valueStyle={r.data.overdue.length ? { color: "#cf1322" } : undefined} />
              </Card>
            </Col>
          </Row>
          <Row gutter={[16, 16]}>
            <Col xs={24} xl={12}>
              <Card size="small" className="section" title={<SectionTitle title={`Who you emailed or messaged (${r.data.since} to ${r.data.until})`} description="Emails and DMs you logged, and messages sent through outreach." />}>
                {r.data.contacted.length === 0 ? (
                  <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Nobody in this period" />
                ) : (
                  <List
                    size="small"
                    dataSource={r.data.contacted}
                    renderItem={(c) => (
                      <List.Item>
                        <Space wrap size={6}>
                          {c.contact_id ? <Link to={`/connections/${c.contact_id}`}>{c.name}</Link> : <span>{c.name}</span>}
                          {c.company && <Typography.Text type="secondary">{c.company}</Typography.Text>}
                          <Tag>{c.channel}</Tag>
                          {c.purpose && <Tag>{c.purpose}</Tag>}
                          {c.replied ? <Tag color="green">Replied</Tag> : <Tag>No reply yet</Tag>}
                          <Typography.Text type="secondary">{when(c.at)}</Typography.Text>
                        </Space>
                      </List.Item>
                    )}
                  />
                )}
              </Card>
            </Col>
            <Col xs={24} xl={12}>
              <Card size="small" className="section" title={<SectionTitle title={"Waiting for a response"} description="Messages and applications where the other side hasn't answered yet." />}>
                <Items items={r.data.waiting} empty="You're not waiting on anyone" />
              </Card>
            </Col>
            <Col xs={24} xl={12}>
              <Card size="small" className="section" title={<SectionTitle title={"Overdue follow-ups and tasks"} description="Their date has passed: do them, move the date or close them." />}>
                <Items items={r.data.overdue} empty="Nothing overdue" />
              </Card>
            </Col>
            <Col xs={24} xl={12}>
              <Card size="small" className="section" title={<SectionTitle title={"What to do next"} description="The next steps coming up, soonest first." />}>
                <Items items={r.data.next_steps} empty="Nothing planned. Add a task or set a follow-up date." />
              </Card>
            </Col>
            <Col xs={24} xl={12}>
              <Card size="small" className="section" title={<SectionTitle title={"Companies you've applied to"} description="Applications in this period and where each one stands." />}>
                <AppliedList items={r.data.applied_all} empty="No applications recorded yet" />
              </Card>
            </Col>
            <Col xs={24} xl={12}>
              <Card size="small" className="section" title={<SectionTitle title={`Completed ${r.data.period_label.toLowerCase()}`} description="What you finished in this period." />}>
                {r.data.completed.length === 0 ? (
                  <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Nothing completed in this period" />
                ) : (
                  <List
                    size="small"
                    dataSource={r.data.completed}
                    renderItem={(e) => (
                      <List.Item>
                        <Space wrap size={6}>
                          <Link to={recordLink(e.source, e.record_id, e.contact_id)}>{e.title}</Link>
                          <Tag>{e.kind_label}</Tag>
                          <Typography.Text type="secondary">{when(e.at)}</Typography.Text>
                        </Space>
                      </List.Item>
                    )}
                  />
                )}
              </Card>
            </Col>
          </Row>
        </>
      )}
    </Space>
  );
}

/** Everything that happened, newest first: activities, messages, applications, stage changes, saved items. */
function Log() {
  const today = localDate();
  const navigate = useNavigate();
  const options = useQuery({ queryKey: ["activity-options"], queryFn: api.activityOptions, staleTime: Infinity });
  const [range, setRange] = useState<[Dayjs | null, Dayjs | null] | null>(null);
  const [sources, setSources] = useState<string[]>([]);
  const [text, setText] = useState("");
  const q = useDebounced(text, 300);
  const [page, setPage] = useState(1);
  const log = useQuery({
    queryKey: ["activity-log", today, range?.[0]?.format("YYYY-MM-DD"), range?.[1]?.format("YYYY-MM-DD"), sources.join(","), q, page],
    queryFn: () =>
      api.activityLog(today, {
        since: range?.[0]?.format("YYYY-MM-DD"),
        until: range?.[1]?.format("YYYY-MM-DD"),
        sources: sources.join(",") || undefined,
        q: q || undefined,
        page,
        page_size: 50,
      }),
    placeholderData: (prev) => prev,
  });
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Space wrap>
        <Input.Search allowClear placeholder="Search the log" value={text} onChange={(e) => { setText(e.target.value); setPage(1); }} style={{ width: 260 }} />
        <DatePicker.RangePicker value={range} onChange={(v) => { setRange(v as [Dayjs | null, Dayjs | null] | null); setPage(1); }} allowEmpty={[true, true]} />
        <Select
          mode="multiple"
          allowClear
          placeholder="All kinds of records"
          style={{ minWidth: 260 }}
          value={sources}
          onChange={(v) => { setSources(v); setPage(1); }}
          options={(options.data?.log_sources ?? []).map((s) => ({ value: s.key, label: s.label }))}
        />
      </Space>
      {log.isError && <Alert type="error" showIcon message="The log couldn't be loaded." />}
      {log.data && (
        <Typography.Text type="secondary">
          {count(log.data.total, "entry", "entries")} from {log.data.since} to {log.data.until}
        </Typography.Text>
      )}
      <Table<LogEntry>
        rowKey={(e) => `${e.source}-${e.record_id}-${e.at}`}
        size="small"
        loading={log.isFetching}
        dataSource={log.data?.items ?? []}
        onRow={(e) => ({ onClick: () => navigate(recordLink(e.source, e.record_id, e.contact_id)), style: { cursor: "pointer" } })}
        pagination={{ current: page, pageSize: 50, total: log.data?.total ?? 0, onChange: setPage, showSizeChanger: false }}
        columns={[
          { title: "When", dataIndex: "at", width: 170, render: (v: string) => when(v) },
          { title: "What", dataIndex: "kind_label", width: 170, render: (v: string, e) => <Space size={4}><Tag>{v}</Tag>{e.direction === "inbound" && <Tag color="green">Received</Tag>}</Space> },
          {
            title: "Details",
            dataIndex: "title",
            render: (v: string, e) => (
              <Space direction="vertical" size={0}>
                <Typography.Text>{v}</Typography.Text>
                {e.detail && <Typography.Text type="secondary" style={{ fontSize: 12 }}>{e.detail}</Typography.Text>}
              </Space>
            ),
          },
          { title: "Person", dataIndex: "contact_name", width: 180, render: (v: string | null) => v ?? "" },
          { title: "Company", dataIndex: "company_name", width: 180, render: (v: string | null) => v ?? "" },
          { title: "Status", dataIndex: "status_label", width: 140, render: (v: string | null, e) => (v ? <Tag color={STATUS_COLOR[e.status ?? ""]}>{v}</Tag> : null) },
        ]}
      />
    </Space>
  );
}

/** The record of what you did. Inside Insights it shows only the log: its report repeated figures shown there. */
export function ActivityPage({ logOnly = false }: { logOnly?: boolean }) {
  const today = localDate();
  const [params, setParams] = useSearchParams();
  const openId = params.get("open");
  const [adding, setAdding] = useState(false);
  const one = useQuery({ queryKey: ["activity-one", openId], queryFn: () => api.activity(today, openId!), enabled: !!openId });
  const close = () => {
    params.delete("open");
    setParams(params, { replace: true });
  };
  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <PageHeader
        path="/activity"
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setAdding(true)}>
            Add activity
          </Button>
        }
      />
      {logOnly ? (
        <Log />
      ) : (
        <Tabs
          items={[
            { key: "report", label: "Report", children: <Report /> },
            { key: "log", label: "Log", children: <Log /> },
          ]}
        />
      )}
      <ActivityForm open={adding} onClose={() => setAdding(false)} />
      <ActivityForm open={!!openId && !!one.data} activity={one.data ?? null} onClose={close} />
    </Space>
  );
}
