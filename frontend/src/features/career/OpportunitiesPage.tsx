import { PlusOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Card, Empty, Input, Select, Space, Switch, Table, Tag, Typography } from "antd";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api } from "../../api/client";
import { localDate } from "../../lib/dates";
import { OPPORTUNITY_COLOR, SOURCE_LABEL, labelOf } from "./labels";
import { OpportunityDrawer } from "./OpportunityDrawer";

// Where an opportunity can be, in the order it moves.
const PIPELINE = ["saved", "interested", "preparing", "applied", "interviewing", "offer"];

export function OpportunitiesPage() {
  const today = localDate();
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState<string | undefined>(params.get("status") ?? undefined);
  const [kind, setKind] = useState<string | undefined>();
  const [q, setQ] = useState("");
  const [openOnly, setOpenOnly] = useState(true);
  const [appliedOnly, setAppliedOnly] = useState(params.get("applied") === "1");
  const [page, setPage] = useState(1);
  const openId = params.get("open");
  const options = useQuery({ queryKey: ["career-options"], queryFn: api.careerOptions, staleTime: Infinity });
  const list = useQuery({
    queryKey: ["opportunities", "list", today, status, kind, q, openOnly, appliedOnly, page],
    queryFn: () =>
      api.opportunities(today, { status, kind, q: q || undefined, open_only: openOnly && !status, applied: appliedOnly, page, page_size: 25 }),
    placeholderData: (prev) => prev,
  });
  const setOpen = (id: string | null) => {
    const next = new URLSearchParams(params);
    if (id) next.set("open", id);
    else next.delete("open");
    setParams(next, { replace: true });
  };
  const counts = list.data?.counts ?? {};
  const filtered = !!(status || kind || q || appliedOnly);

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} align="start" wrap>
        <div>
          <Typography.Title level={3} style={{ marginBottom: 4 }}>
            Opportunities
          </Typography.Title>
          <Typography.Text type="secondary">
            Jobs, contracts, referrals and collaborations, and every application: where it stands, which resume went out and what to do next.
          </Typography.Text>
        </div>
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen("new")}>
          Add opportunity
        </Button>
      </Space>

      <Card size="small">
        <Space wrap>
          {PIPELINE.map((s) => (
            <Tag.CheckableTag
              key={s}
              checked={status === s}
              onChange={(on) => {
                setStatus(on ? s : undefined);
                setPage(1);
              }}
              style={{ padding: "4px 10px", border: "1px solid #f0f0f0" }}
            >
              {labelOf(options.data?.statuses, s)} <Typography.Text strong>{counts[s] ?? 0}</Typography.Text>
            </Tag.CheckableTag>
          ))}
        </Space>
      </Card>

      <Space wrap>
        <Input.Search
          placeholder="Search by title, company, country or notes"
          allowClear
          style={{ width: 320 }}
          onSearch={(v) => {
            setQ(v.trim());
            setPage(1);
          }}
        />
        <Select
          allowClear
          placeholder="Any status"
          style={{ width: 180 }}
          value={status}
          onChange={(v) => {
            setStatus(v);
            setPage(1);
          }}
          options={(options.data?.statuses ?? []).map((s) => ({ value: s.key, label: s.label }))}
        />
        <Select
          allowClear
          placeholder="Any type"
          style={{ width: 200 }}
          value={kind}
          onChange={(v) => {
            setKind(v);
            setPage(1);
          }}
          options={(options.data?.kinds ?? []).map((k) => ({ value: k.key, label: k.label }))}
        />
        <Space>
          <Switch
            checked={appliedOnly}
            onChange={(v) => {
              setAppliedOnly(v);
              setPage(1);
            }}
          />
          <Typography.Text>Applications only</Typography.Text>
        </Space>
        <Space>
          <Switch
            checked={openOnly}
            disabled={!!status}
            onChange={(v) => {
              setOpenOnly(v);
              setPage(1);
            }}
          />
          <Typography.Text>Hide closed</Typography.Text>
        </Space>
      </Space>

      {list.isError ? (
        <Alert type="error" showIcon message="Opportunities couldn't be loaded." description={list.error.message} />
      ) : list.data && list.data.total === 0 && !filtered ? (
        <Empty
          description={
            openOnly
              ? "Nothing open. Add an opportunity, or import your LinkedIn archive from the Dashboard to bring in your job applications and saved jobs."
              : "No opportunities yet. Add one, or import your LinkedIn archive from the Dashboard."
          }
        />
      ) : (
        <Table
          rowKey="id"
          size="middle"
          loading={list.isFetching && !list.data}
          dataSource={list.data?.items ?? []}
          scroll={{ x: 980 }}
          onRow={(r) => ({ onClick: () => setOpen(r.id), style: { cursor: "pointer" } })}
          pagination={{ current: page, pageSize: 25, total: list.data?.total ?? 0, showSizeChanger: false, onChange: setPage }}
          columns={[
            {
              title: "Opportunity",
              render: (_, r) => (
                <Space direction="vertical" size={0}>
                  <Typography.Text strong>{r.title}</Typography.Text>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    {[r.company?.name ?? r.company_name, labelOf(options.data?.kinds, r.kind), r.country].filter(Boolean).join(" · ")}
                  </Typography.Text>
                </Space>
              ),
            },
            {
              title: "Status",
              width: 140,
              render: (_, r) => <Tag color={OPPORTUNITY_COLOR[r.status]}>{labelOf(options.data?.statuses, r.status)}</Tag>,
            },
            {
              title: "Applied",
              width: 120,
              render: (_, r) => <span style={{ fontVariantNumeric: "tabular-nums" }}>{r.applied_on ?? "–"}</span>,
            },
            {
              title: "Next action",
              render: (_, r) =>
                r.next_action || r.next_action_on ? (
                  <Space direction="vertical" size={0}>
                    <Typography.Text style={{ fontSize: 13 }}>{r.next_action ?? "Next step"}</Typography.Text>
                    {r.next_action_on && (
                      <Typography.Text type={r.overdue ? "danger" : "secondary"} style={{ fontSize: 12, fontVariantNumeric: "tabular-nums" }}>
                        {r.overdue ? `Overdue since ${r.next_action_on}` : r.next_action_on}
                      </Typography.Text>
                    )}
                  </Space>
                ) : (
                  <Typography.Text type="secondary">–</Typography.Text>
                ),
            },
            { title: "Resume", width: 170, render: (_, r) => r.resume?.name ?? <Typography.Text type="secondary">–</Typography.Text> },
            {
              title: "From",
              width: 140,
              render: (_, r) => (
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  {SOURCE_LABEL[r.source]}
                  {r.outreach_count ? ` · ${r.outreach_count} outreach` : ""}
                </Typography.Text>
              ),
            },
          ]}
        />
      )}
      <OpportunityDrawer id={openId} onClose={() => setOpen(null)} onCreated={(id) => setOpen(id)} />
    </Space>
  );
}
