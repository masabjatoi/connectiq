import { useQuery } from "@tanstack/react-query";
import { Alert, Card, Col, DatePicker, Empty, Row, Select, Skeleton, Space, Statistic, Table, Typography } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../../api/client";
import type { Analytics, AnalyticsWeek } from "../../api/types";
import { columnPath, niceScale, share } from "../../lib/charts";
import { localDate } from "../../lib/dates";
import { HBarChart } from "../workspace/Charts";
import { PageHeader, SectionTitle } from "../../components/PageHeader";

const FMT = "YYYY-MM-DD";

/** The same number of days just before the chosen range, for comparisons. */
function previousRange(since: Dayjs, until: Dayjs): [Dayjs, Dayjs] {
  const days = until.diff(since, "day") + 1;
  return [since.subtract(days, "day"), since.subtract(1, "day")];
}

function change(now: number, before: number | undefined, days: number): string {
  if (before === undefined) return " ";
  const d = now - before;
  const span = `previous ${days} days`;
  if (d === 0) return `Same as the ${span}`;
  return `${d > 0 ? "+" : ""}${d.toLocaleString()} vs the ${span}`;
}

export function AnalyticsPage() {
  const today = localDate();
  const [range, setRange] = useState<[Dayjs, Dayjs]>([dayjs(today).subtract(89, "day"), dayjs(today)]);
  const [country, setCountry] = useState<string | undefined>();
  const [since, until] = range;
  const [prevSince, prevUntil] = previousRange(since, until);
  const days = until.diff(since, "day") + 1;
  const now = useQuery({
    queryKey: ["analytics", today, since.format(FMT), until.format(FMT), country],
    queryFn: () => api.analytics(today, { since: since.format(FMT), until: until.format(FMT), country }),
    placeholderData: (prev) => prev,
  });
  const before = useQuery({
    queryKey: ["analytics", today, prevSince.format(FMT), prevUntil.format(FMT), country],
    queryFn: () => api.analytics(today, { since: prevSince.format(FMT), until: prevUntil.format(FMT), country }),
    enabled: days <= 366,
  });

  const a = now.data;
  const p = before.data?.totals;
  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <PageHeader
        path="/analytics"
        description={
          <>
            How your outreach and job search are going, counted from your records: {since.format("D MMM YYYY")} to {until.format("D MMM YYYY")}
            {country ? `, people in ${country}` : ""}.
          </>
        }
        extra={
        <Space wrap>
          <DatePicker.RangePicker
            allowClear={false}
            value={range}
            disabledDate={(d) => d.isAfter(dayjs(today))}
            presets={[
              { label: "Last 30 days", value: [dayjs(today).subtract(29, "day"), dayjs(today)] },
              { label: "Last 90 days", value: [dayjs(today).subtract(89, "day"), dayjs(today)] },
              { label: "Last 12 months", value: [dayjs(today).subtract(364, "day"), dayjs(today)] },
            ]}
            onChange={(v) => v && v[0] && v[1] && setRange([v[0], v[1]])}
          />
          <Select
            allowClear
            showSearch
            placeholder="All countries"
            style={{ width: 200 }}
            value={country}
            onChange={setCountry}
            options={(a?.countries ?? []).map((c) => ({ value: c, label: c }))}
          />
        </Space>
        }
      />

      {now.isError ? (
        <Alert type="error" showIcon message="Analytics couldn't be loaded." description={now.error.message} />
      ) : !a ? (
        <Skeleton active />
      ) : (
        <>
          <Row gutter={[16, 16]}>
            {(
              [
                ["Messages you sent", a.totals.outreach_sent + a.totals.linkedin_sent, p && p.outreach_sent + p.linkedin_sent],
                ["Replies logged", a.totals.replies, p?.replies],
                ["Applications", a.totals.applications, p?.applications],
                ["New connections", a.totals.new_connections, p?.new_connections],
              ] as [string, number, number | undefined][]
            ).map(([title, value, prev]) => (
              <Col xs={12} lg={6} key={title}>
                <Card size="small" style={{ height: "100%" }}>
                  <Statistic title={title} value={value} />
                  <div className="ciq-stat-change">{change(value, prev, days)}</div>
                </Card>
              </Col>
            ))}
          </Row>

          <Card
            className="section"
            title={<SectionTitle title="Messages by week" description="What you sent and received each week in this period." />}
            extra={
              <span className="ciq-legend">
                <span>
                  <i style={{ background: "#257de0" }} />
                  Sent
                </span>
                <span>
                  <i style={{ background: "#c5ccd4" }} />
                  Received
                </span>
              </span>
            }
          >
            <WeekChart weeks={a.weeks} />
            <Typography.Paragraph type="secondary" style={{ margin: "12px 0 0", fontSize: 12 }}>
              Outreach you logged in ConnectIQ plus LinkedIn messages from your imported archive, which stops at the date you exported it.
              {country ? " With a country chosen, only logged outreach is counted: archive conversations aren't all linked to a contact." : ""}
            </Typography.Paragraph>
          </Card>

          <Row gutter={[16, 16]}>
            <Col xs={24} lg={12}>
              <Card className="section" title={<SectionTitle title={"Where opportunities stand"} description="How many opportunities reached each stage, from saved to offer." />} extra={<Link to="/opportunities">Opportunities</Link>} style={{ height: "100%" }}>
                <Funnel a={a} />
              </Card>
            </Col>
            <Col xs={24} lg={12}>
              <Card className="section" title={<SectionTitle title={"Outreach by purpose"} description="Why you reached out, and how often people replied for each reason." />} extra={<Link to="/outreach">Outreach CRM</Link>} style={{ height: "100%" }}>
                <Purposes a={a} />
              </Card>
            </Col>
          </Row>

          <Row gutter={[16, 16]}>
            <Col xs={24} lg={14}>
              <RankingQuality />
            </Col>
            <Col xs={24} lg={10}>
              <Usage a={a} />
            </Col>
          </Row>
        </>
      )}
    </Space>
  );
}

function useWidth<T extends HTMLElement>(): [React.RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    setWidth(el.clientWidth);
    const observer = new ResizeObserver((entries) => setWidth(entries[0]?.contentRect.width ?? el.clientWidth));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

const H = 240;
const PAD = { top: 12, right: 8, bottom: 26, left: 40 };

function WeekChart({ weeks }: { weeks: AnalyticsWeek[] }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const data = weeks.map((w) => ({ week: w.week, sent: w.outreach_sent + w.linkedin_sent, received: w.replies + w.linkedin_received }));
  if (data.every((d) => d.sent === 0 && d.received === 0)) {
    return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No messages in this period" />;
  }
  const plotW = Math.max(0, width - PAD.left - PAD.right);
  const plotH = H - PAD.top - PAD.bottom;
  const baseline = PAD.top + plotH;
  const scale = niceScale(Math.max(0, ...data.map((d) => Math.max(d.sent, d.received))));
  // Messages are whole numbers: never label the axis 0.25.
  const max = Math.max(scale.max, 1);
  const ticks = scale.ticks.filter((t) => Number.isInteger(t));
  const slot = data.length ? plotW / data.length : 0;
  const colW = Math.max(1, Math.min(14, (slot - 4) / 2));
  const y = (v: number) => (v / max) * plotH;
  const every = Math.max(1, Math.ceil(data.length / Math.max(2, Math.floor(plotW / 64))));
  const hovered = hover !== null ? data[hover] : undefined;
  return (
    <div className="ciq-viz ciq-columns" ref={ref} onPointerLeave={() => setHover(null)}>
      {width > 0 && (
        <svg width={width} height={H} role="img" aria-label="Messages sent and received by week">
          {ticks.map((t) => (
            <g key={t}>
              <line className="ciq-grid" x1={PAD.left} x2={PAD.left + plotW} y1={baseline - y(t)} y2={baseline - y(t)} />
              <text className="ciq-axis-text" x={PAD.left - 6} y={baseline - y(t)} dy="0.32em" textAnchor="end">
                {t.toLocaleString()}
              </text>
            </g>
          ))}
          <line className="ciq-baseline" x1={PAD.left} x2={PAD.left + plotW} y1={baseline} y2={baseline} />
          {data.map((d, i) => {
            const x = PAD.left + i * slot + (slot - colW * 2 - 2) / 2;
            return (
              <g key={d.week}>
                <path className={`ciq-column${hover === i ? " is-hover" : ""}`} d={columnPath(x, baseline, colW, y(d.sent), 3)} />
                <path className={`ciq-column is-quiet${hover === i ? " is-hover" : ""}`} d={columnPath(x + colW + 2, baseline, colW, y(d.received), 3)} />
                {i % every === 0 && (
                  <text className="ciq-axis-text" x={PAD.left + i * slot + slot / 2} y={baseline + 16} textAnchor="middle">
                    {dayjs(d.week).format("D MMM")}
                  </text>
                )}
                <rect
                  className="ciq-hit"
                  x={PAD.left + i * slot}
                  y={PAD.top}
                  width={slot}
                  height={plotH}
                  tabIndex={0}
                  aria-label={`Week of ${dayjs(d.week).format("D MMM YYYY")}: ${d.sent} sent, ${d.received} received`}
                  onPointerEnter={() => setHover(i)}
                  onFocus={() => setHover(i)}
                  onBlur={() => setHover(null)}
                />
              </g>
            );
          })}
        </svg>
      )}
      {hovered && hover !== null && (
        <div
          className="ciq-chart-tip"
          style={{
            left: Math.min(Math.max(PAD.left + hover * slot + slot / 2, 80), width - 80),
            top: Math.max(0, baseline - y(Math.max(hovered.sent, hovered.received)) - 64),
          }}
        >
          <strong>
            {hovered.sent} sent · {hovered.received} received
          </strong>
          <span>week of {dayjs(hovered.week).format("D MMM YYYY")}</span>
        </div>
      )}
    </div>
  );
}

function Funnel({ a }: { a: Analytics }) {
  const items = a.funnel.filter((f) => f.count > 0).map((f) => ({ key: f.status, label: f.label, value: f.count }));
  if (!items.length) return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No opportunities found or applied to in this period" />;
  const total = items.reduce((s, i) => s + i.value, 0);
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <HBarChart items={items} total={total} ariaLabel="Opportunities by status" />
      {a.kinds.length > 0 && (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {a.kinds.map((k) => `${k.count} ${k.label.toLowerCase()}`).join(" · ")}
        </Typography.Text>
      )}
    </Space>
  );
}

function Purposes({ a }: { a: Analytics }) {
  if (!a.purposes.length) return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No outreach started in this period" />;
  return (
    <Table
      size="small"
      rowKey="purpose"
      pagination={false}
      dataSource={a.purposes}
      columns={[
        { title: "Purpose", dataIndex: "label" },
        { title: "Sent", dataIndex: "sent", align: "right" },
        { title: "Replied", dataIndex: "replied", align: "right" },
        {
          title: "Reply rate",
          align: "right",
          render: (_, r) => (r.sent ? share(r.replied, r.sent) : "–"),
        },
        { title: "Led somewhere", dataIndex: "positive", align: "right" },
      ]}
    />
  );
}

function RankingQuality() {
  const objectives = useQuery({ queryKey: ["priority-objectives"], queryFn: api.priorityObjectives, staleTime: Infinity });
  const [objective, setObjective] = useState<string | undefined>();
  const key = objective ?? objectives.data?.find((o) => o.current_version !== null)?.key;
  const ev = useQuery({ queryKey: ["evaluation", key], queryFn: () => api.evaluation(key as string), enabled: !!key });
  const pct = (v: number | null) => (v === null ? "–" : `${Math.round(v * 100)}%`);
  return (
    <Card
      className="section"
      title={<SectionTitle title="Suggestion quality" description="Of the people you judged on Daily Priorities, how many of the top suggestions you marked worth contacting." />}
      style={{ height: "100%" }}
      extra={
        <Select
          size="small"
          style={{ width: 200 }}
          placeholder="Objective"
          value={key}
          onChange={setObjective}
          options={(objectives.data ?? []).map((o) => ({ value: o.key, label: o.label }))}
        />
      }
    >
      {!key ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={<span>No rankings yet. Run one from <Link to="/priorities">Daily Priorities</Link>.</span>} />
      ) : !ev.data ? (
        <Skeleton active paragraph={{ rows: 3 }} />
      ) : (
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Typography.Text type="secondary">
            Measured against your own judgments: mark suggestions as worth contacting or not in{" "}
            <Link to="/priorities">Daily Priorities</Link>. You judged {ev.data.judged} of {ev.data.ranked.toLocaleString()} ranked people.
            {!ev.data.enough && ` Judge at least ${ev.data.min_judged} for these numbers to mean much.`}
          </Typography.Text>
          <Table
            size="small"
            rowKey="k"
            pagination={false}
            dataSource={ev.data.at}
            columns={[
              { title: "Top", render: (_, r) => `${r.k}` },
              { title: "You judged", dataIndex: "judged", align: "right" },
              { title: "Worth contacting", align: "right", render: (_, r) => `${r.relevant} (${pct(r.precision)})` },
              { title: "Of all you marked worth it", align: "right", render: (_, r) => pct(r.recall) },
              { title: "Order quality", align: "right", render: (_, r) => pct(r.ndcg) },
            ]}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            Of the top {ev.data.outcomes.top}: you reached out to {ev.data.outcomes.reached}, {ev.data.outcomes.replied} replied and{" "}
            {ev.data.outcomes.positive} led somewhere (interested, a meeting or an opportunity). Order quality is NDCG: 100% means the people you marked worth it are ranked above the ones you didn't.
          </Typography.Text>
        </Space>
      )}
    </Card>
  );
}

function Usage({ a }: { a: Analytics }) {
  const t = a.usage.totals;
  const features = Object.entries(a.usage.features);
  const NAMES: Record<string, string> = { chat: "Chat", research: "Research", content: "Content" };
  return (
    <Card className="section" title={<SectionTitle title={"AI and search usage"} description="How often the AI and web search ran, and their estimated cost." />} style={{ height: "100%" }}>
      <Row gutter={[16, 16]}>
        <Col span={8}>
          <Statistic title="Model calls" value={t.calls} />
        </Col>
        <Col span={8}>
          <Statistic title="Web searches" value={t.searches} />
        </Col>
        <Col span={8}>
          <Statistic
            title="Estimated cost"
            value={t.estimated_cost === null ? "–" : `$${t.estimated_cost.toFixed(2)}`}
          />
        </Col>
      </Row>
      <Typography.Paragraph type="secondary" style={{ fontSize: 12, margin: "12px 0" }}>
        {(t.input_tokens + t.output_tokens).toLocaleString()} tokens ({t.input_tokens.toLocaleString()} in, {t.output_tokens.toLocaleString()} out)
        {t.failed ? `, ${t.failed} failed calls` : ""}.{" "}
        {a.usage.prices_set
          ? "Cost uses the prices set in .env."
          : "To see what AI use costs, set your provider's prices in .env (LLM_PRICE_INPUT_PER_MTOK and the others). Until then, cost shows only when nothing has been used."}
      </Typography.Paragraph>
      {features.length > 0 && (
        <Table
          size="small"
          rowKey={([f]) => f}
          pagination={false}
          dataSource={features}
          columns={[
            { title: "Used for", render: (_, [f]) => NAMES[f] ?? f },
            { title: "Calls", align: "right", render: (_, [, v]) => v.calls },
            { title: "Searches", align: "right", render: (_, [, v]) => v.searches },
            { title: "Tokens", align: "right", render: (_, [, v]) => (v.input_tokens + v.output_tokens).toLocaleString() },
          ]}
        />
      )}
    </Card>
  );
}
