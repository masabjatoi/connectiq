import { useQuery } from "@tanstack/react-query";
import { Alert, Card, Empty, Input, Select, Space, Switch, Table, Tag, Typography } from "antd";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { api } from "../../api/client";
import { localDate } from "../../lib/dates";
import { OutreachDrawer, STATUS_COLOR } from "./OutreachDrawer";

// The pipeline, in the order work moves through it.
const PIPELINE = [
  "researching",
  "awaiting_approval",
  "draft_ready",
  "awaiting_response",
  "follow_up_due",
  "replied",
  "interested",
  "meeting_scheduled",
  "opportunity_identified",
];

export function OutreachPage() {
  const today = localDate();
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState<string | undefined>(params.get("status") ?? undefined);
  const [purpose, setPurpose] = useState<string | undefined>();
  const [q, setQ] = useState("");
  const [openOnly, setOpenOnly] = useState(true);
  const [page, setPage] = useState(1);
  const openId = params.get("open");
  const options = useQuery({ queryKey: ["outreach-options"], queryFn: api.outreachOptions, staleTime: Infinity });
  const list = useQuery({
    queryKey: ["outreach", "list", today, status, purpose, q, openOnly, page],
    queryFn: () => api.outreachList(today, { status, purpose, q: q || undefined, open_only: openOnly && !status, page, page_size: 25 }),
    placeholderData: (prev) => prev,
  });
  const label = (k: string) => options.data?.statuses.find((s) => s.key === k)?.label ?? k;
  const setOpen = (id: string | null) => {
    const next = new URLSearchParams(params);
    if (id) next.set("open", id);
    else next.delete("open");
    setParams(next, { replace: true });
  };
  const counts = list.data?.counts ?? {};
  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <div>
        <Typography.Title level={3} style={{ marginBottom: 4 }}>
          Outreach CRM
        </Typography.Title>
        <Typography.Text type="secondary">
          Every conversation you start, with drafts you approve. ConnectIQ never sends anything: you send it yourself and mark it as sent.
        </Typography.Text>
      </div>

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
              {label(s)} <Typography.Text strong>{counts[s] ?? 0}</Typography.Text>
            </Tag.CheckableTag>
          ))}
        </Space>
      </Card>

      <Space wrap>
        <Input.Search placeholder="Search by name, company or position" allowClear style={{ width: 320 }} onSearch={(v) => { setQ(v.trim()); setPage(1); }} />
        <Select
          allowClear
          placeholder="Any status"
          style={{ width: 200 }}
          value={status}
          onChange={(v) => { setStatus(v); setPage(1); }}
          options={(options.data?.statuses ?? []).map((s) => ({ value: s.key, label: s.label }))}
        />
        <Select
          allowClear
          placeholder="Any purpose"
          style={{ width: 200 }}
          value={purpose}
          onChange={(v) => { setPurpose(v); setPage(1); }}
          options={(options.data?.purposes ?? []).map((p) => ({ value: p.key, label: p.label }))}
        />
        <Space>
          <Switch checked={openOnly} onChange={(v) => { setOpenOnly(v); setPage(1); }} disabled={!!status} />
          <Typography.Text>Hide finished</Typography.Text>
        </Space>
      </Space>

      {list.isError ? (
        <Alert type="error" showIcon message="Outreach couldn't be loaded." />
      ) : list.data && list.data.total === 0 && !status && !purpose && !q ? (
        <Empty
          description={
            <span>
              No outreach yet. Start one from <Link to="/priorities">Daily Priorities</Link> or a person's page.
            </span>
          }
        />
      ) : (
        <Table
          rowKey="id"
          size="middle"
          loading={list.isFetching && !list.data}
          dataSource={list.data?.items ?? []}
          scroll={{ x: 900 }}
          onRow={(r) => ({ onClick: () => setOpen(r.id), style: { cursor: "pointer" } })}
          pagination={{ current: page, pageSize: 25, total: list.data?.total ?? 0, showSizeChanger: false, onChange: setPage }}
          columns={[
            {
              title: "Person",
              render: (_, r) => (
                <Space direction="vertical" size={0}>
                  <Typography.Text strong>{r.contact.full_name ?? "(no name)"}</Typography.Text>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    {[r.contact.position, r.contact.company_name].filter(Boolean).join(" · ")}
                  </Typography.Text>
                </Space>
              ),
            },
            { title: "Purpose", width: 150, render: (_, r) => r.purpose_label },
            {
              title: "Status",
              width: 170,
              render: (_, r) => (
                <Space direction="vertical" size={0}>
                  <Tag color={STATUS_COLOR[r.effective_status]}>{r.status_label}</Tag>
                  {r.reply_detected_at && <Typography.Text type="success" style={{ fontSize: 12 }}>Reply in archive</Typography.Text>}
                </Space>
              ),
            },
            {
              title: "Follow-up",
              width: 130,
              render: (_, r) =>
                r.next_follow_up_on ? (
                  <Typography.Text type={r.next_follow_up_on < today ? "danger" : undefined}>{r.next_follow_up_on}</Typography.Text>
                ) : (
                  "–"
                ),
            },
            { title: "Next step", render: (_, r) => <Typography.Text style={{ fontSize: 13 }}>{r.next_step}</Typography.Text> },
          ]}
        />
      )}
      <OutreachDrawer id={openId} onClose={() => setOpen(null)} />
    </Space>
  );
}
