import { useQuery } from "@tanstack/react-query";
import { Alert, Col, Row, Skeleton, Switch, Table, Typography } from "antd";
import { useMemo, useState } from "react";

import { api } from "../../api/client";
import type { Job } from "../../api/types";
import { monthLabel, share } from "../../lib/charts";
import { HBarChart, MonthColumnChart } from "./Charts";

interface Props {
  job: Job;
  onPickCategory: (key: string) => void;
  onPickLevel: (key: string) => void;
}

const LAST = new Set(["other", "unknown"]);

export function OverviewTab({ job, onPickCategory, onPickLevel }: Props) {
  const [asTable, setAsTable] = useState(false);
  const stats = useQuery({ queryKey: ["stats", job.id, job.rules_version], queryFn: () => api.stats(job.id) });

  // Biggest first; "Other" and "Unknown" always at the end so they don't crowd the real categories.
  const categoryBars = useMemo(
    () =>
      job.category_counts
        .filter((c) => c.count > 0)
        .sort((a, b) => Number(LAST.has(a.key)) - Number(LAST.has(b.key)) || b.count - a.count)
        .map((c) => ({ key: c.key, label: c.label, value: c.count })),
    [job.category_counts],
  );
  const levelBars = (stats.data?.by_seniority ?? []).map((l) => ({ key: l.key, label: l.label, value: l.count }));
  const total = job.valid_rows;

  return (
    <>
      <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: 12 }}>
        <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <Switch size="small" checked={asTable} onChange={setAsTable} aria-label="Show as tables" />
          Show as tables
        </label>
      </div>
      {stats.isError && <Alert type="error" showIcon message={(stats.error as Error).message} />}
      <Row gutter={[32, 24]}>
        <Col xs={24} lg={12}>
          <Typography.Title level={5}>Connections by category</Typography.Title>
          <Typography.Paragraph type="secondary" style={{ marginTop: -4 }}>
            A connection can be in more than one category. Click a bar to see those people.
          </Typography.Paragraph>
          {asTable ? (
            <CountTable rows={categoryBars} total={total} first="Category" />
          ) : (
            <HBarChart items={categoryBars} total={total} onSelect={onPickCategory} ariaLabel="Connections by category" />
          )}
        </Col>
        <Col xs={24} lg={12}>
          <Typography.Title level={5}>Connections by seniority</Typography.Title>
          <Typography.Paragraph type="secondary" style={{ marginTop: -4 }}>
            From the job title. Click a bar to see those people.
          </Typography.Paragraph>
          {stats.isPending ? (
            <Skeleton active />
          ) : asTable ? (
            <CountTable rows={levelBars} total={total} first="Seniority" />
          ) : (
            <HBarChart items={levelBars} total={total} onSelect={onPickLevel} ariaLabel="Connections by seniority" />
          )}
        </Col>
        <Col span={24}>
          <Typography.Title level={5}>Connections added per month</Typography.Title>
          {stats.data && (
            <Typography.Paragraph type="secondary" style={{ marginTop: -4 }}>
              From the "Connected On" date.
              {stats.data.without_date > 0 && ` ${stats.data.without_date.toLocaleString()} connections have no date and aren't shown.`}
            </Typography.Paragraph>
          )}
          {stats.isPending ? (
            <Skeleton active />
          ) : !stats.data || stats.data.by_month.length === 0 ? (
            <Typography.Text type="secondary">No connection dates in this file.</Typography.Text>
          ) : asTable ? (
            <Table
              size="small"
              rowKey="month"
              pagination={{ pageSize: 12, showSizeChanger: false }}
              dataSource={[...stats.data.by_month].reverse()}
              columns={[
                { title: "Month", dataIndex: "month", render: (m: string) => monthLabel(m) },
                { title: "Connections", dataIndex: "count", align: "right", render: (n: number) => n.toLocaleString() },
              ]}
            />
          ) : (
            <MonthColumnChart months={stats.data.by_month} ariaLabel="Connections added per month" />
          )}
        </Col>
      </Row>
    </>
  );
}

function CountTable({ rows, total, first }: { rows: { key: string; label: string; value: number }[]; total: number; first: string }) {
  return (
    <Table
      size="small"
      rowKey="key"
      pagination={false}
      dataSource={rows}
      columns={[
        { title: first, dataIndex: "label" },
        { title: "Connections", dataIndex: "value", align: "right", render: (n: number) => n.toLocaleString() },
        { title: "Share", key: "share", align: "right", render: (_: unknown, r) => share(r.value, total) },
      ]}
    />
  );
}
