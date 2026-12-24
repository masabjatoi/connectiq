import {
  ApartmentOutlined,
  BarChartOutlined,
  BookOutlined,
  CalendarOutlined,
  CheckSquareOutlined,
  DashboardOutlined,
  EditOutlined,
  FlagOutlined,
  HistoryOutlined,
  MessageOutlined,
  ProfileOutlined,
  SearchOutlined,
  SettingOutlined,
  SolutionOutlined,
  TeamOutlined,
} from "@ant-design/icons";
import type { ReactNode } from "react";

export interface PageInfo {
  path: string;
  title: string;
  /** One plain sentence: what this page is for. Shown under the title and as the menu tooltip. */
  description: string;
  icon: ReactNode;
  group: NavGroup | null; // null: not in the menu (reached another way)
}

export type NavGroup = "Today" | "Network" | "Career and content" | "Looking back" | "Account";
export const NAV_GROUPS: NavGroup[] = ["Today", "Network", "Career and content", "Looking back", "Account"];

// The one place pages are named and described; the menu and every page header read from here.
// Pages with group null are not in the menu: they are tabs of another page (their line shows inside the tab) or
// reached another way (Search). Their old addresses redirect to the tab.
export const PAGES: PageInfo[] = [
  {
    path: "/",
    title: "Today",
    description: "What needs you today: what's due, drafts to approve and where things stand.",
    icon: <DashboardOutlined />,
    group: "Today",
  },
  {
    path: "/priorities",
    title: "Priorities",
    description: "Pick today's goal. ConnectIQ ranks the people most worth contacting for it and shows why.",
    icon: <FlagOutlined />,
    group: "Today",
  },
  {
    path: "/outreach",
    title: "Conversations",
    description: "Every conversation you've started: with whom, why, what was said and what happens next.",
    icon: <MessageOutlined />,
    group: "Today",
  },
  {
    path: "/connections",
    title: "People",
    description: "Everyone in your LinkedIn network, what's known about them and where each fact came from.",
    icon: <TeamOutlined />,
    group: "Network",
  },
  {
    path: "/companies",
    title: "Companies",
    description: "The companies your connections work at, with researched facts and their sources.",
    icon: <ApartmentOutlined />,
    group: "Network",
  },
  {
    path: "/opportunities",
    title: "Opportunities",
    description: "Jobs, referrals and leads you're tracking, from saved to applied to offer, and the resumes you send.",
    icon: <SolutionOutlined />,
    group: "Career and content",
  },
  {
    path: "/saved-posts",
    title: "Saved",
    description: "LinkedIn posts, articles and research you saved, with your notes.",
    icon: <BookOutlined />,
    group: "Career and content",
  },
  {
    path: "/content",
    title: "Content",
    description: "Plan, write and review your own LinkedIn posts week by week. You publish them yourself.",
    icon: <EditOutlined />,
    group: "Career and content",
  },
  {
    path: "/analytics",
    title: "Insights",
    description: "How your outreach and job search are going over time, and a dated record of what you did.",
    icon: <BarChartOutlined />,
    group: "Looking back",
  },
  {
    path: "/settings",
    title: "Settings",
    description: "Imports, how ConnectIQ sorts people into categories, and the optional AI assistant and web research.",
    icon: <SettingOutlined />,
    group: null,
  },
  // Tabs of the pages above: their line shows at the top of the tab.
  {
    path: "/work",
    title: "All tasks",
    description: "Your tasks, follow-ups and application steps in one list: overdue, due today and coming up.",
    icon: <CheckSquareOutlined />,
    group: null,
  },
  {
    path: "/follow-ups",
    title: "Needs a follow-up",
    description: "Who to get back to, from your outreach, follow-up dates you saved and your LinkedIn conversations, by the day it's due.",
    icon: <CalendarOutlined />,
    group: null,
  },
  {
    path: "/career",
    title: "Resumes",
    description: "Your resume versions and the applications each one went to.",
    icon: <ProfileOutlined />,
    group: null,
  },
  {
    path: "/activity",
    title: "History",
    description: "A dated record of everything you've done: messages, calls, applications and notes.",
    icon: <HistoryOutlined />,
    group: null,
  },
  {
    path: "/search",
    title: "Search",
    description: "Results across people, companies, conversations, notes, opportunities and posts.",
    icon: <SearchOutlined />,
    group: null,
  },
];

export const NAV = PAGES.filter((p) => p.group !== null);

export function page(path: string): PageInfo {
  const found = PAGES.find((p) => p.path === path);
  if (!found) throw new Error(`No page registered for ${path}`);
  return found;
}

/** The menu entry a path belongs to: the longest matching prefix ("/connections/123" is Connections). */
export function activeNav(pathname: string): string {
  const match = NAV.filter((n) => (n.path === "/" ? pathname === "/" : pathname === n.path || pathname.startsWith(`${n.path}/`)))
    .sort((a, b) => b.path.length - a.path.length)[0];
  // A page outside the menu (Search) selects nothing rather than pretending to be the Dashboard.
  return match?.path ?? "";
}
