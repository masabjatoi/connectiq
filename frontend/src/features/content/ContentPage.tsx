import { LeftOutlined, PlusOutlined, RightOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Calendar, Empty, Input, Segmented, Select, Skeleton, Space, Table, Typography } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api } from "../../api/client";
import type { ContentPost, PostStatus } from "../../api/types";
import { PageHeader, Section } from "../../components/PageHeader";
import { localDate } from "../../lib/dates";
import { useDebounced } from "../../lib/useDebounced";
import { type EditorTarget, PostEditor } from "./PostEditor";
import { StatusDot } from "./status";

type View = "week" | "month" | "list";

const monday = (d: Dayjs) => d.subtract((d.day() + 6) % 7, "day").startOf("day");
const iso = (d: Dayjs) => d.format("YYYY-MM-DD");

function PostChip({ post, onOpen }: { post: ContentPost; onOpen: (id: string) => void }) {
  return (
    <button type="button" className={`post-chip${post.overdue ? " is-overdue" : ""}`} onClick={() => onOpen(post.id)} title={post.title}>
      <span className="post-chip-title">
        <StatusDot status={post.status} />
        {post.title}
      </span>
      <span className="post-chip-meta">
        {post.status_label}
        {post.category_label ? ` · ${post.category_label}` : ""}
        {post.overdue ? " · past its day" : ""}
      </span>
    </button>
  );
}

function Overview({ onOpen }: { onOpen: (id: string) => void }) {
  const today = localDate();
  const o = useQuery({ queryKey: ["content", "overview", today], queryFn: () => api.contentOverview(today) });
  if (o.isPending) return <Skeleton active paragraph={{ rows: 1 }} />;
  if (o.isError) return null;
  const d = o.data;
  const stats = [
    { label: "Planned this week", value: d.this_week.filter((p) => p.status !== "published").length },
    { label: "Waiting for review", value: d.in_review },
    { label: "Past their day, not posted", value: d.overdue.length, warn: d.overdue.length > 0 },
    { label: "Published this month", value: d.published_this_month },
  ];
  return (
    <div className="content-overview">
      <div className="next-post">
        <div className="stat-label">Next post</div>
        {d.next_post ? (
          <button type="button" className="next-post-link" onClick={() => onOpen(d.next_post!.id)}>
            <span className="next-post-title">{d.next_post.title}</span>
            <span className="muted-count">
              {dayjs(d.next_post.planned_for).format("dddd, D MMM")} · <StatusDot status={d.next_post.status} />
              {d.next_post.status_label}
            </span>
          </button>
        ) : (
          <Typography.Text type="secondary">Nothing planned from today on. Give a post a day to see it here.</Typography.Text>
        )}
      </div>
      {stats.map((s) => (
        <div key={s.label} className="stat">
          <div className="stat-label">{s.label}</div>
          <div className={`stat-value${s.warn ? " is-warn" : ""}`}>{s.value}</div>
        </div>
      ))}
    </div>
  );
}

function WeekView({ onOpen, onNew }: { onOpen: (id: string) => void; onNew: (day: string | null) => void }) {
  const today = localDate();
  const [start, setStart] = useState(() => monday(dayjs()));
  const end = start.add(6, "day");
  const cal = useQuery({
    queryKey: ["content", "calendar", iso(start), iso(end), today],
    queryFn: () => api.contentCalendar(today, iso(start), iso(end)),
    placeholderData: (prev) => prev,
  });
  const thisWeek = iso(start) === iso(monday(dayjs()));
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Space wrap style={{ width: "100%", justifyContent: "space-between" }}>
        <Space>
          <Button icon={<LeftOutlined />} aria-label="Previous week" onClick={() => setStart(start.subtract(7, "day"))} />
          <Button onClick={() => setStart(monday(dayjs()))} disabled={thisWeek}>
            This week
          </Button>
          <Button icon={<RightOutlined />} aria-label="Next week" onClick={() => setStart(start.add(7, "day"))} />
          <Typography.Text strong>
            {start.format("D MMM")} – {end.format("D MMM YYYY")}
          </Typography.Text>
        </Space>
      </Space>
      {cal.isError ? (
        <Alert type="error" showIcon message="The week couldn't be loaded." />
      ) : (
        <div className="week-layout">
          <div className="week-board">
            {(cal.data?.days ?? Array.from({ length: 7 }, (_, i) => ({ day: iso(start.add(i, "day")), posts: [] }))).map((d) => {
              const day = dayjs(d.day);
              const isToday = d.day === today;
              return (
                <div key={d.day} className={`week-day${isToday ? " is-today" : ""}`}>
                  <div className="week-day-head">
                    <span className="week-day-name">{day.format("ddd")}</span>
                    <span className="week-day-date">{day.format("D MMM")}</span>
                  </div>
                  <div className="week-day-posts">
                    {d.posts.map((p) => (
                      <PostChip key={p.id} post={p} onOpen={onOpen} />
                    ))}
                    <button type="button" className="week-add" onClick={() => onNew(d.day)} aria-label={`Plan a post for ${day.format("dddd D MMMM")}`}>
                      <PlusOutlined /> Plan
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
          <div className="week-unscheduled">
            <div className="week-day-head">
              <span className="week-day-name">Not scheduled</span>
              <span className="muted-count">{cal.data?.unscheduled.length ?? 0}</span>
            </div>
            <div className="week-day-posts">
              {(cal.data?.unscheduled ?? []).map((p) => (
                <PostChip key={p.id} post={p} onOpen={onOpen} />
              ))}
              {cal.data && cal.data.unscheduled.length === 0 && <Typography.Text type="secondary">Ideas and drafts without a day appear here.</Typography.Text>}
              <button type="button" className="week-add" onClick={() => onNew(null)}>
                <PlusOutlined /> New idea
              </button>
            </div>
          </div>
        </div>
      )}
    </Space>
  );
}

function MonthView({ onOpen, onNew }: { onOpen: (id: string) => void; onNew: (day: string | null) => void }) {
  const today = localDate();
  const [month, setMonth] = useState(() => dayjs().startOf("month"));
  // The grid shows whole weeks: from the Monday before the 1st to six weeks later.
  const start = monday(month);
  const end = start.add(41, "day");
  const cal = useQuery({
    queryKey: ["content", "calendar", iso(start), iso(end), today],
    queryFn: () => api.contentCalendar(today, iso(start), iso(end)),
    placeholderData: (prev) => prev,
  });
  const byDay = new Map((cal.data?.days ?? []).map((d) => [d.day, d.posts]));
  return (
    <Calendar
      className="content-month"
      value={month}
      onPanelChange={(d) => setMonth(d.startOf("month"))}
      onSelect={(d, info) => {
        if (info.source === "date" && (byDay.get(iso(d)) ?? []).length === 0) onNew(iso(d));
        if (info.source !== "date") setMonth(d.startOf("month"));
      }}
      cellRender={(d, info) => {
        if (info.type !== "date") return info.originNode;
        const posts = byDay.get(iso(d)) ?? [];
        return (
          <div className="month-cell" onClick={(e) => posts.length && e.stopPropagation()}>
            {posts.slice(0, 3).map((p) => (
              <button key={p.id} type="button" className="month-post" onClick={() => onOpen(p.id)} title={`${p.title} (${p.status_label})`}>
                <StatusDot status={p.status} />
                {p.title}
              </button>
            ))}
            {posts.length > 3 && <span className="muted-count">+{posts.length - 3} more</span>}
          </div>
        );
      }}
    />
  );
}

function ListView({ onOpen }: { onOpen: (id: string) => void }) {
  const today = localDate();
  const options = useQuery({ queryKey: ["content", "options"], queryFn: api.contentOptions, staleTime: Infinity });
  const [status, setStatus] = useState<PostStatus[]>([]);
  const [category, setCategory] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const q = useDebounced(search, 300);
  const [page, setPage] = useState(1);
  const list = useQuery({
    queryKey: ["content", "posts", status, category, q, page, today],
    queryFn: () => api.contentPosts(today, { status, category, q: q || undefined, page, page_size: 25 }),
    placeholderData: (prev) => prev,
  });
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Space wrap>
        <Input.Search allowClear placeholder="Search titles, text and notes" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} style={{ width: 280 }} />
        <Select
          mode="multiple"
          allowClear
          placeholder="Any status"
          style={{ minWidth: 200 }}
          value={status}
          onChange={(v: PostStatus[]) => { setStatus(v); setPage(1); }}
          options={(options.data?.statuses ?? []).map((s) => ({ value: s.key, label: s.label }))}
          maxTagCount="responsive"
        />
        <Select
          mode="multiple"
          allowClear
          placeholder="Any category"
          style={{ minWidth: 200 }}
          value={category}
          onChange={(v: string[]) => { setCategory(v); setPage(1); }}
          options={(options.data?.categories ?? []).map((c) => ({ value: c.key, label: c.label }))}
          maxTagCount="responsive"
        />
      </Space>
      <Table<ContentPost>
        rowKey="id"
        size="middle"
        loading={list.isFetching}
        dataSource={list.data?.items ?? []}
        scroll={{ x: 760 }}
        onRow={(row) => ({ onClick: () => onOpen(row.id), style: { cursor: "pointer" } })}
        locale={{ emptyText: <Empty description={q || status.length || category.length ? "No posts match these filters" : "No posts yet. Start with an idea."} /> }}
        pagination={{ current: page, pageSize: 25, total: list.data?.total ?? 0, showSizeChanger: false, onChange: setPage }}
        columns={[
          {
            title: "Post",
            render: (_, p) => (
              <Space direction="vertical" size={0}>
                <Typography.Text strong>{p.title}</Typography.Text>
                {p.body && (
                  <Typography.Text type="secondary" ellipsis style={{ maxWidth: 520, fontSize: 13 }}>
                    {p.body}
                  </Typography.Text>
                )}
              </Space>
            ),
          },
          { title: "Status", width: 160, render: (_, p) => <span><StatusDot status={p.status} />{p.status_label}</span> },
          { title: "Category", width: 150, render: (_, p) => p.category_label ?? <Typography.Text type="secondary">—</Typography.Text> },
          {
            title: "Day",
            width: 140,
            render: (_, p) => {
              const d = p.published_at ?? p.planned_for;
              return d ? <Typography.Text type={p.overdue ? "danger" : undefined}>{dayjs(d).format("D MMM YYYY")}</Typography.Text> : <Typography.Text type="secondary">Not scheduled</Typography.Text>;
            },
          },
          { title: "Length", width: 90, align: "right", render: (_, p) => <Typography.Text type={p.over_limit ? "danger" : "secondary"} className="muted-count">{p.characters.toLocaleString()}</Typography.Text> },
        ]}
      />
    </Space>
  );
}

export function ContentPage() {
  const [view, setView] = useState<View>(() => (localStorage.getItem("connectiq.content.view") as View | null) ?? "week");
  const [editing, setEditing] = useState<EditorTarget | null>(null);
  // Opened from search or a link: /content?open=<post id>.
  const [params, setParams] = useSearchParams();
  const linked = params.get("open");
  useEffect(() => {
    if (linked) {
      setEditing({ id: linked });
      setParams({}, { replace: true });
    }
  }, [linked]);
  const options = useQuery({ queryKey: ["content", "options"], queryFn: api.contentOptions, staleTime: Infinity });
  const open = (id: string) => setEditing({ id });
  const create = (day: string | null) => setEditing({ newOn: day });
  const choose = (v: View) => {
    localStorage.setItem("connectiq.content.view", v);
    setView(v);
  };

  return (
    <div className="page-stack">
      <PageHeader
        path="/content"
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={() => create(null)}>
            New post
          </Button>
        }
      />
      <Overview onOpen={open} />
      <Section
        title="Your posts"
        description="Week shows each day's posts and the ideas still without a day. Click a post to write, improve or see its history."
        extra={
          <Segmented
            value={view}
            onChange={(v) => choose(v as View)}
            options={[
              { value: "week", label: "Week" },
              { value: "month", label: "Month" },
              { value: "list", label: "All posts" },
            ]}
          />
        }
      >
        {view === "week" && <WeekView onOpen={open} onNew={create} />}
        {view === "month" && <MonthView onOpen={open} onNew={create} />}
        {view === "list" && <ListView onOpen={open} />}
      </Section>
      <PostEditor target={editing} options={options.data} onClose={() => setEditing(null)} />
    </div>
  );
}
