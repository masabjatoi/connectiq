import { useQuery } from "@tanstack/react-query";
import { Alert, Card, Col, DatePicker, Empty, Input, List, Row, Select, Skeleton, Space, Tag, Typography } from "antd";
import type { Dayjs } from "dayjs";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { api } from "../../api/client";
import { localDate } from "../../lib/dates";
import { recordLink } from "./links";
import { PageHeader } from "../../components/PageHeader";

const TYPES = [
  { value: "contact", label: "People" },
  { value: "company", label: "Companies" },
  { value: "outreach", label: "Conversations" },
  { value: "activity", label: "Activities and notes" },
  { value: "opportunity", label: "Opportunities" },
  { value: "saved", label: "Saved posts and research" },
];

/** Full results for a search, with filters by kind, date and status. */
export function SearchPage() {
  const today = localDate();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const [types, setTypes] = useState<string[]>([]);
  const [range, setRange] = useState<[Dayjs | null, Dayjs | null] | null>(null);
  const res = useQuery({
    queryKey: ["search", "full", q, types.join(","), range?.[0]?.format("YYYY-MM-DD"), range?.[1]?.format("YYYY-MM-DD")],
    queryFn: () => api.searchFull(today, q, { types: types.join(",") || undefined, since: range?.[0]?.format("YYYY-MM-DD"), until: range?.[1]?.format("YYYY-MM-DD") }),
    enabled: q.trim().length >= 2,
  });
  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <PageHeader path="/search" />
      <Space wrap>
        <Input.Search
          defaultValue={q}
          key={q}
          placeholder="People, companies, messages, notes, opportunities"
          style={{ width: 380, maxWidth: "100%" }}
          onSearch={(v) => setParams(v.trim() ? { q: v.trim() } : {})}
          allowClear
        />
        <Select mode="multiple" allowClear placeholder="Everything" style={{ minWidth: 240, maxWidth: "100%" }} value={types} onChange={setTypes} options={TYPES} />
        <DatePicker.RangePicker value={range} onChange={(v) => setRange(v as [Dayjs | null, Dayjs | null] | null)} allowEmpty={[true, true]} />
      </Space>
      {q.trim().length < 2 ? (
        <Empty description="Type at least two letters" />
      ) : res.isPending ? (
        <Skeleton active />
      ) : res.isError ? (
        <Alert type="error" showIcon message="The search couldn't be run." />
      ) : res.data.groups.every((g) => g.total === 0) ? (
        <Empty description={res.data.interpreted_as ? `No one found. Searched for: ${res.data.interpreted_as}` : `Nothing matches "${q}"`} />
      ) : (
        <Row gutter={[16, 16]}>
          {res.data.interpreted_as && (
            <Col span={24}>
              <Typography.Text type="secondary">Showing: {res.data.interpreted_as}</Typography.Text>
            </Col>
          )}
          {res.data.groups
            .filter((g) => g.total > 0)
            .map((g) => (
              <Col xs={24} xl={12} key={g.type}>
                <Card size="small" title={`${g.label} (${g.total.toLocaleString()})`}>
                  <List
                    size="small"
                    dataSource={g.hits}
                    renderItem={(h) => (
                      <List.Item>
                        <Space direction="vertical" size={0}>
                          <Space wrap size={4}>
                            <Link to={recordLink(h.type, h.id, h.contact_id)}>{h.title}</Link>
                            {h.status_label && <Tag>{h.status_label}</Tag>}
                            {h.date && <Typography.Text type="secondary">{h.date}</Typography.Text>}
                          </Space>
                          {h.subtitle && <Typography.Text type="secondary" style={{ fontSize: 12 }}>{h.subtitle}</Typography.Text>}
                          {h.snippet && <Typography.Text style={{ fontSize: 12 }}>{h.snippet}</Typography.Text>}
                        </Space>
                      </List.Item>
                    )}
                  />
                  {g.total > g.hits.length && (
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      Showing the best {g.hits.length}. Narrow the search or pick only this kind to see more.
                    </Typography.Text>
                  )}
                </Card>
              </Col>
            ))}
        </Row>
      )}
    </Space>
  );
}
