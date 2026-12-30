import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Card, Empty, InputNumber, Skeleton, Space, Tag } from "antd";
import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../../api/client";
import { SectionTitle } from "../../components/PageHeader";
import { StatGrid } from "../../components/Stats";
import { localDate, showDate } from "../../lib/dates";
import { FactList } from "./FactList";
import { directoryLink } from "./filters";
import { FounderSettingsModal } from "./FounderSettings";
import { labelOf, placeOf, useFounderOptions } from "./shared";
import type { WeeklyItem } from "./types";

const KIND: Record<WeeklyItem["kind"], { label: string; color?: string }> = {
  reply: { label: "Answer them", color: "blue" },
  due: { label: "Planned for now", color: "gold" },
  engage: { label: "First step", color: "green" },
  research: { label: "Research first" },
};

function WeekRow({ item, strategies }: { item: WeeklyItem; strategies: { key: string; label: string }[] | undefined }) {
  const f = item.founder;
  return (
    <li className="founder-week">
      <div className="founder-week-main">
        <div className="founder-week-head">
          <Link to={`/founders/${f.id}`} className="founder-name">
            {f.name}
          </Link>
          <span className="founder-quiet">{[f.company_name, placeOf(f)].filter(Boolean).join(" · ")}</span>
          <Tag color={KIND[item.kind].color}>{KIND[item.kind].label}</Tag>
        </div>
        <p className="founder-week-action">{item.first_action}</p>
        <FactList
          lines={[
            ["Why", item.why],
            ["Company", item.company],
            ["Opportunity", item.opportunity],
            ["What you can bring", item.contribution],
            ["Still unknown", item.missing.join(", ")],
            ["Approach", labelOf(strategies, item.strategy)],
          ]}
        />
      </div>
      <div className="founder-week-side">
        <strong>{item.effort_hours < 1 ? `${Math.round(item.effort_hours * 60)} min` : `${item.effort_hours} h`}</strong>
        <span>{f.score ? `Score ${f.score}` : "No score yet"}</span>
        <span>Look again {showDate(item.next_on)}</span>
      </div>
    </li>
  );
}

export function FounderOverview() {
  const today = localDate();
  const [hours, setHours] = useState<number | null>(null);
  const [settings, setSettings] = useState(false);
  const summary = useQuery({ queryKey: ["founders", "summary", today], queryFn: () => api.founderSummary(today) });
  const week = useQuery({
    queryKey: ["founders", "weekly", today, hours],
    queryFn: () => api.founderWeekly(today, hours),
    placeholderData: (prev) => prev,
  });
  const activity = useQuery({ queryKey: ["founders", "activity"], queryFn: api.founderActivity });
  const options = useFounderOptions();
  const s = summary.data;
  if (summary.isError) return <Alert type="error" showIcon message="Founders couldn't be loaded." description={summary.error.message} />;
  if (!s) return <Skeleton active />;
  if (!s.total)
    return (
      <Empty description="No founders yet. Import your LinkedIn connections, or find startups outside your network.">
        <Link to="/founders?tab=research">
          <Button type="primary">Find startups</Button>
        </Link>
      </Empty>
    );
  return (
    <div className="page-stack">
      <StatGrid
        items={[
          { label: "Founders listed", value: s.total, to: directoryLink(), hint: `${s.connections.toLocaleString()} connections, ${s.discoveries.toLocaleString()} outside` },
          { label: "Confirmed founders", value: s.confirmed, to: directoryLink({ founder_status: "confirmed" }), hint: "A public source says so" },
          { label: "Startups", value: s.startups, to: directoryLink({ venture_type: "startup" }), hint: "Build their own product" },
          { label: "Pakistan", value: s.pakistan, to: directoryLink({ segment: "pakistan" }) },
          { label: "England", value: s.england, to: directoryLink({ segment: "england" }) },
          { label: "Not contacted yet", value: s.not_reached, to: "/founders?tab=directory" },
          { label: "Companies researched", value: s.companies_researched, to: directoryLink({ research_status: "done" }) },
          { label: "With an opportunity", value: s.with_opportunity, hint: "At least one idea" },
          { label: "Ideas ready to show", value: s.ideas_ready },
          { label: "Follow-ups due", value: s.due, warn: s.due > 0, hint: "Dates you set yourself" },
          { label: "Not enough evidence", value: s.insufficient, to: directoryLink({ research_status: "insufficient" }) },
        ]}
      />
      <Card
        className="section founder-plan"
        title={<SectionTitle title="This week" description={`Who is worth your time in the week of ${showDate(week.data?.week_of)}, best first. Nothing is sent for you.`} />}
        extra={
          <Space wrap>
            <label className="founder-hours">
              Hours you have
              <InputNumber min={1} max={60} value={hours ?? week.data?.hours} onChange={(v) => setHours(v)} aria-label="Hours you have this week" />
            </label>
            <Button onClick={() => setSettings(true)}>Settings</Button>
          </Space>
        }
      >
        {week.isError ? (
          <Alert type="error" showIcon message="The plan couldn't be loaded." />
        ) : week.data?.items.length ? (
          <>
            <ul className="plain-list">
              {week.data.items.map((i) => (
                <WeekRow key={i.founder.id} item={i} strategies={options.data?.strategies} />
              ))}
            </ul>
            <p className="founder-quiet founder-foot">
              {week.data.planned_hours} of {week.data.hours} hours planned.
              {week.data.left_out > 0 && ` ${week.data.left_out} more ready, but they don't fit this week.`} People who haven't answered you are left out.
            </p>
          </>
        ) : (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Nobody to plan yet. Research a few founders first." />
        )}
      </Card>
      <Card className="section" title={<SectionTitle title="Research activity" description="What was added or changed lately, and by whom." />}>
        {activity.data?.length ? (
          <ul className="plain-list founder-log">
            {activity.data.slice(0, 15).map((a, i) => (
              <li key={`${a.at}-${i}`}>
                <span className="founder-quiet">{showDate(a.at)}</span>
                <span>
                  {a.founder_id && (
                    <>
                      <Link to={`/founders/${a.founder_id}`}>{a.name}</Link>:{" "}
                    </>
                  )}
                  {a.what}
                </span>
                <span className="founder-quiet">{a.who}</span>
              </li>
            ))}
          </ul>
        ) : (
          <span className="founder-quiet">Nothing yet.</span>
        )}
      </Card>
      <FounderSettingsModal open={settings} onClose={() => setSettings(false)} />
    </div>
  );
}
