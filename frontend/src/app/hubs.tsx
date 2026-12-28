import { Navigate, useLocation, useSearchParams } from "react-router-dom";

import { TabbedPage } from "../components/TabbedPage";
import { ActivityPage } from "../features/activity/ActivityPage";
import { WorkPage } from "../features/activity/WorkPage";
import { AnalyticsPage } from "../features/career/AnalyticsPage";
import { CareerPage } from "../features/career/CareerPage";
import { OpportunitiesPage } from "../features/career/OpportunitiesPage";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { FounderDirectory } from "../features/founders/FounderDirectory";
import { FounderFind } from "../features/founders/FounderFind";
import { FounderOverview } from "../features/founders/FounderOverview";
import { FounderPipeline } from "../features/founders/FounderPipeline";
import { InboxPage } from "../features/outreach/InboxPage";
import { OutreachPage } from "../features/outreach/OutreachPage";

// Pages that bring several views together. Each view is the page it used to be, shown as a tab.

export function TodayPage() {
  return (
    <TabbedPage
      path="/"
      tabs={[
        { key: "overview", label: "Overview", content: <DashboardPage /> },
        { key: "tasks", label: "All tasks", content: <WorkPage /> },
      ]}
    />
  );
}

export function ConversationsPage() {
  const [params] = useSearchParams();
  // A link to one outreach, or to outreach with a status, opens the outreach tab.
  if (!params.get("tab") && (params.get("open") || params.get("status"))) return <MovedTo to="/outreach" tab="outreach" />;
  return (
    <TabbedPage
      path="/outreach"
      tabs={[
        { key: "chats", label: "Chats", content: <InboxPage /> },
        { key: "outreach", label: "Outreach", content: <OutreachPage /> },
      ]}
    />
  );
}

export function FoundersPage() {
  return (
    <TabbedPage
      path="/founders"
      tabs={[
        { key: "overview", label: "Overview", content: <FounderOverview /> },
        { key: "directory", label: "Directory", content: <FounderDirectory /> },
        { key: "pipeline", label: "Pipeline", content: <FounderPipeline /> },
        { key: "research", label: "Find and research", content: <FounderFind /> },
      ]}
    />
  );
}

export function OpportunitiesHub() {
  return (
    <TabbedPage
      path="/opportunities"
      tabs={[
        { key: "pipeline", label: "Opportunities", content: <OpportunitiesPage /> },
        { key: "resumes", label: "Resumes", content: <CareerPage /> },
      ]}
    />
  );
}

export function InsightsPage() {
  return (
    <TabbedPage
      path="/analytics"
      tabs={[
        { key: "trends", label: "Trends", content: <AnalyticsPage /> },
        { key: "history", label: "History", content: <ActivityPage logOnly /> },
      ]}
    />
  );
}

/** An old address: open the tab that replaced it, keeping anything else in the address (such as ?open=). */
export function MovedTo({ to, tab }: { to: string; tab: string }) {
  const { search } = useLocation();
  const params = new URLSearchParams(search);
  params.set("tab", tab);
  return <Navigate to={`${to}?${params.toString()}`} replace />;
}
