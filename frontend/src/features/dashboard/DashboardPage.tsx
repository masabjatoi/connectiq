import { RightOutlined, UploadOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Col, Empty, Row, Skeleton, Table, Tag, Typography } from "antd";
import dayjs from "dayjs";
import { Link, useNavigate } from "react-router-dom";

import { api } from "../../api/client";
import type { FieldName, FieldState, WorkItem } from "../../api/types";
import { PageHeader, Section } from "../../components/PageHeader";
import { StatGrid } from "../../components/Stats";
import { localDate } from "../../lib/dates";
import { count } from "../../lib/plural";
import { FIELD_LABEL, STATE_COLOR, STATE_LABEL } from "../../lib/provenance";
import { recordLink } from "../activity/links";
import { useMe } from "../auth/useMe";
import { ImportsSection } from "../imports/ImportsSection";
import { SetupGuide, SetupReminder } from "../setup/SetupGuide";

const STATES: FieldState[] = ["manually_verified", "verified", "unverified", "inferred", "conflicting", "unknown"];
const pct = (part: number, whole: number) => (whole ? `${Math.round((part / whole) * 100)}%` : "–");

function DueList({ items, today }: { items: WorkItem[]; today: string }) {
  if (items.length === 0) return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Nothing due today or overdue. Plan your next steps under All tasks." />;
  return (
    <div className="today-list">
      {items.map((it) => {
        const overdue = !!it.date && it.date < today;
        return (
          <Link key={`${it.source}:${it.id}`} to={recordLink(it.source, it.id, it.contact_id)} className="today-row">
            <span className={`today-when${overdue ? " is-overdue" : ""}`}>{it.date ? (overdue ? `${dayjs(today).diff(dayjs(it.date), "day")}d overdue` : "Today") : "No date"}</span>
            <span style={{ minWidth: 0 }}>
              <div className="today-title">{it.title}</div>
              {(it.contact_name || it.company_name) && <div className="today-sub">{[it.contact_name, it.company_name].filter(Boolean).join(" · ")}</div>}
            </span>
            <span className="today-kind">{it.source === "opportunity" ? "Application" : it.kind_label}</span>
          </Link>
        );
      })}
    </div>
  );
}

function Shortcut({ to, title, sub, value, warn }: { to: string; title: string; sub?: string; value?: number; warn?: boolean }) {
  return (
    <Link to={to} className="shortcut">
      <span className="shortcut-text">
        <div className="shortcut-title">{title}</div>
        {sub && <div className="shortcut-sub">{sub}</div>}
      </span>
      {value !== undefined ? <span className={`shortcut-count${warn ? " is-warn" : ""}`}>{value.toLocaleString()}</span> : <RightOutlined style={{ color: "rgba(16,24,40,0.45)" }} />}
    </Link>
  );
}

export function DashboardPage() {
  const navigate = useNavigate();
  const me = useMe();
  const today = localDate();
  const board = useQuery({ queryKey: ["dashboard"], queryFn: api.dashboard });
  const work = useQuery({ queryKey: ["work", today], queryFn: () => api.work(today) });
  const content = useQuery({ queryKey: ["content", "overview", today], queryFn: () => api.contentOverview(today) });
  const priorities = useQuery({ queryKey: ["priority-day", today], queryFn: () => api.priorityDay(today) });
  const objectives = useQuery({ queryKey: ["priority-objectives"], queryFn: api.priorityObjectives, staleTime: 60_000 });

  const header = (
    <PageHeader
      path="/"
      description=""
      extra={
        <Link to="/settings?tab=imports&import=archive">
          <Button icon={<UploadOutlined />}>Import data</Button>
        </Link>
      }
    />
  );
  if (board.isPending) return <div className="page-stack">{header}<Skeleton active /></div>;
  if (board.isError) return <div className="page-stack">{header}<Alert type="error" showIcon message="The dashboard couldn't be loaded." description={board.error.message} /></div>;
  const d = board.data;
  if (d.network.contacts === 0 && !me.data?.setup_finished) {
    return (
      <div className="page-stack">
        {header}
        <SetupGuide people={0} />
      </div>
    );
  }
  if (d.network.contacts === 0) {
    return (
      <div className="page-stack">
        {header}
        <Alert
          type="info"
          showIcon
          message="Start by importing your LinkedIn data"
          description="Request your data from LinkedIn (Settings & Privacy, Data privacy, Get a copy of your data), then upload the archive below. Just the connections CSV works too."
        />
        <ImportsSection />
      </div>
    );
  }

  const n = d.network;
  const go = (params: Record<string, string>) => navigate(`/connections?${new URLSearchParams(params).toString()}`);
  const sections = work.data?.sections ?? [];
  const overdue = sections.find((s) => s.key === "overdue");
  const dueToday = sections.find((s) => s.key === "today");
  const due = [...(overdue?.items ?? []), ...(dueToday?.items ?? [])].slice(0, 8);
  const dueTotal = (overdue?.total ?? 0) + (dueToday?.total ?? 0);
  const objective = priorities.data?.objective;
  const objectiveLabel = objective ? objectives.data?.find((o) => o.key === objective.primary_objective)?.label : null;
  const nextPost = content.data?.next_post;
  // Same source as the "Due today and overdue" list beside it, so the two never disagree.
  const overdueTotal = overdue?.total ?? 0;

  return (
    <div className="page-stack">
      {header}
      <SetupReminder />

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={15}>
          <Section
            title="Due today and overdue"
            description="Your tasks, reminders and application steps that need you now. Click one to open it."
            extra={<Link to="/?tab=tasks">{dueTotal > due.length ? `All ${dueTotal} tasks` : "All tasks"}</Link>}
            style={{ height: "100%" }}
          >
            {work.isPending ? <Skeleton active paragraph={{ rows: 3 }} /> : <DueList items={due} today={today} />}
          </Section>
        </Col>
        <Col xs={24} lg={9}>
          <Section title="Shortcuts" description="Where to go next." style={{ height: "100%" }}>
            <div className="shortcut-list">
              <Shortcut
                to="/priorities"
                title="People to contact today"
                sub={objectiveLabel ? `Ranked for: ${objectiveLabel}` : "Choose today's goal to get a ranked list"}
              />
              <Shortcut
                to="/?tab=tasks"
                title="Due now"
                sub={overdueTotal ? `${overdueTotal} overdue` : "None overdue"}
                value={work.isPending ? undefined : dueTotal}
                warn={overdueTotal > 0}
              />
              <Shortcut to="/outreach?tab=outreach&status=awaiting_approval" title="Drafts waiting for your approval" sub="Nothing is sent without you" value={d.outreach.drafts_awaiting_approval} />
              <Shortcut
                to="/content"
                title="Your next LinkedIn post"
                sub={nextPost ? `${nextPost.title} · ${dayjs(nextPost.planned_for).format("ddd D MMM")}` : "Nothing planned from today on"}
              />
            </div>
          </Section>
        </Col>
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Section title="Outreach" description="Messages you prepared in ConnectIQ and how people respond." extra={<Link to="/outreach?tab=outreach">Outreach</Link>} style={{ height: "100%" }}>
            <StatGrid
              min={140}
              items={[
                { label: "Open conversations", value: d.outreach.outreach_open, to: "/outreach?tab=outreach" },
                { label: "Sent from Outreach", value: d.outreach.outreach_messages_sent, hint: "All time, messages you marked sent" },
                {
                  label: "Response rate",
                  value: d.outreach.response_rate === null ? "–" : `${Math.round(d.outreach.response_rate * 100)}%`,
                  hint: `${d.outreach.outreach_people_replied} of ${count(d.outreach.outreach_people_contacted, "person", "people")} replied`,
                },
                { label: "Meetings scheduled", value: d.outreach.meetings_scheduled },
              ]}
            />
          </Section>
        </Col>
        <Col xs={24} lg={12}>
          <Section title="Job search" description="Opportunities you're tracking and where each stands." extra={<Link to="/opportunities">Opportunities</Link>} style={{ height: "100%" }}>
            {d.career.opportunities ? (
              <StatGrid
                min={120}
                items={[
                  { label: "Open", value: d.career.open, to: "/opportunities" },
                  { label: "Applied", value: d.career.applications, to: "/opportunities?applied=1" },
                  { label: "Interviewing", value: d.career.interviewing },
                  { label: "Offers", value: d.career.offers },
                  { label: "Next steps due", value: d.career.next_actions_due, warn: d.career.next_actions_due > 0 },
                ]}
              />
            ) : (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No opportunities yet. Add one on Opportunities, or import your LinkedIn archive to bring in your applications." />
            )}
          </Section>
        </Col>
      </Row>

      <Section title="Your network" description="Who you know, and how much of their information is filled in. Click a number to see those people.">
        <StatGrid
          items={[
            { label: "People", value: n.contacts, to: "/connections" },
            { label: "Companies", value: n.companies, to: "/companies" },
            { label: "With a known country", value: n.with_country, hint: `${pct(n.with_country, n.contacts)} of your network` },
            { label: "With an email", value: n.with_email, hint: `${pct(n.with_email, n.contacts)} of your network` },
            { label: "New in the latest export", value: n.new_in_latest_import },
            { label: "With conflicting facts", value: n.with_conflicts, warn: n.with_conflicts > 0, hint: n.with_conflicts ? "Check and pick the right one" : "None" },
          ]}
        />
        <Typography.Paragraph type="secondary" style={{ margin: "16px 0 8px" }}>
          How sure each fact is. Verified by you means you entered or confirmed it; inferred means ConnectIQ guessed it from other details.
        </Typography.Paragraph>
        <Table
          size="small"
          pagination={false}
          rowKey="field"
          scroll={{ x: 640 }}
          dataSource={(Object.keys(FIELD_LABEL) as FieldName[]).map((field) => ({ field, ...d.field_states[field] }))}
          columns={[
            { title: "Field", dataIndex: "field", render: (f: FieldName) => FIELD_LABEL[f] },
            ...STATES.map((s) => ({
              title: <Tag color={STATE_COLOR[s]}>{STATE_LABEL[s]}</Tag>,
              dataIndex: s,
              align: "right" as const,
              render: (value: number, record: { field: FieldName }) =>
                value ? <a onClick={() => go({ field: record.field, state: s })}>{value.toLocaleString()}</a> : <Typography.Text type="secondary">0</Typography.Text>,
            })),
          ]}
        />
      </Section>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Section
            title="LinkedIn messages"
            description="From your imported LinkedIn archive: who you've talked to and who replied."
            extra={d.messages.conversations ? <Link to="/outreach">Read your chats</Link> : <Link to="/settings?tab=imports&import=archive">Import your archive</Link>}
            style={{ height: "100%" }}
          >
            {d.messages.conversations ? (
              <StatGrid
                min={140}
                items={[
                  { label: "People messaged", value: d.messages.people_messaged, to: "/connections?has_messages=true" },
                  { label: "People who replied", value: d.messages.people_who_replied, to: "/connections?replied=true" },
                  { label: "Messages sent", value: d.messages.messages_sent },
                  { label: "Messages received", value: d.messages.messages_received },
                ]}
              />
            ) : (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No archive imported yet" />
            )}
            {d.messages.to_review > 0 && (
              <Alert
                style={{ marginTop: 12 }}
                type="info"
                showIcon
                message={<Link to="/settings?tab=imports&import=review">{count(d.messages.to_review, "person", "people")} from your conversations need you to confirm who they are</Link>}
              />
            )}
          </Section>
        </Col>
        <Col xs={24} lg={12}>
          <Section title="Research and saved posts" description="What you've saved and researched, and what the AI cost in the last 30 days." extra={<Link to="/saved-posts">Saved</Link>} style={{ height: "100%" }}>
            <StatGrid
              min={140}
              items={[
                { label: "Saved posts", value: d.research.saved_posts, to: "/saved-posts" },
                { label: "Saved, no notes yet", value: d.research.saved_unread },
                { label: "Companies researched", value: d.research.companies_researched, to: "/companies" },
                {
                  label: "AI use, 30 days",
                  value: d.research.ai_calls_30d,
                  hint: `${d.research.searches_30d} web searches${d.research.estimated_cost_30d === null ? "" : `, about $${d.research.estimated_cost_30d.toFixed(2)}`}`,
                },
              ]}
            />
          </Section>
        </Col>
      </Row>

    </div>
  );
}
