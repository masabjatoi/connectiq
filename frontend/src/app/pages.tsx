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

export type NavGroup = "Today" | "Network" | "Career" | "Content" | "Insights" | "Account";
export const NAV_GROUPS: NavGroup[] = ["Today", "Network", "Career", "Content", "Insights", "Account"];

// The one place pages are named and described; the menu and every page header read from here.
export const PAGES: PageInfo[] = [
  {
    path: "/",
    title: "Dashboard",
    description: "Where things stand today: what's due, what's moving and how your network looks.",
    icon: <DashboardOutlined />,
    group: "Today",
  },
  {
    path: "/priorities",
    title: "Daily Priorities",
    description: "Pick today's goal. ConnectIQ ranks the people most worth contacting for it and shows why.",
    icon: <FlagOutlined />,
    group: "Today",
  },
  {
    path: "/work",
    title: "My Work",
    description: "Your tasks and follow-ups in one list: overdue, due today and coming up.",
    icon: <CheckSquareOutlined />,
    group: "Today",
  },
  {
    path: "/follow-ups",
    title: "Follow-ups",
    description: "Conversations that need a next step from you, by the day it's due.",
    icon: <CalendarOutlined />,
    group: "Today",
  },
  {
    path: "/connections",
    title: "Connections",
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
    path: "/outreach",
    title: "Outreach CRM",
    description: "Every conversation you've started: with whom, why, what was said and what happens next.",
    icon: <MessageOutlined />,
    group: "Network",
  },
  {
    path: "/opportunities",
    title: "Opportunities",
    description: "Jobs, referrals and leads you're tracking, from saved to applied to offer.",
    icon: <SolutionOutlined />,
    group: "Career",
  },
  {
    path: "/career",
    title: "Career & Resume",
    description: "Your resume versions and the applications each one went to.",
    icon: <ProfileOutlined />,
    group: "Career",
  },
  {
    path: "/saved-posts",
    title: "Saved Posts",
    description: "LinkedIn posts, articles and research you saved, with your notes.",
    icon: <BookOutlined />,
    group: "Career",
  },
  {
    path: "/content",
    title: "Content Studio",
    description: "Plan, write and review your own LinkedIn posts week by week. You publish them yourself.",
    icon: <EditOutlined />,
    group: "Content",
  },
  {
    path: "/activity",
    title: "Activity",
    description: "A dated record of everything you've done: messages, calls, applications and notes.",
    icon: <HistoryOutlined />,
    group: "Insights",
  },
  {
    path: "/analytics",
    title: "Analytics",
    description: "How your outreach and job search are going over time.",
    icon: <BarChartOutlined />,
    group: "Insights",
  },
  {
    path: "/settings",
    title: "Settings",
    description: "How ConnectIQ sorts people into categories, and the optional AI assistant and web research.",
    icon: <SettingOutlined />,
    group: "Account",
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
