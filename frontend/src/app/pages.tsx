import {
  ApartmentOutlined,
  ApiOutlined,
  CompassOutlined,
  BarChartOutlined,
  BookOutlined,
  CheckSquareOutlined,
  CommentOutlined,
  DashboardOutlined,
  EditOutlined,
  FlagOutlined,
  HistoryOutlined,
  MessageOutlined,
  ProfileOutlined,
  RocketOutlined,
  SearchOutlined,
  SendOutlined,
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
    description: "Start here: what's due, drafts waiting for your OK, and how your outreach and job search stand.",
    icon: <DashboardOutlined />,
    group: "Today",
  },
  {
    path: "/priorities",
    title: "Priorities",
    description: "Who to write to today. Pick a goal and ConnectIQ ranks your connections for it and shows why. People who haven't answered you are left out.",
    icon: <FlagOutlined />,
    group: "Today",
  },
  {
    path: "/outreach",
    title: "Conversations",
    description: "Read your LinkedIn chats, and prepare and track the messages you send.",
    icon: <MessageOutlined />,
    group: "Today",
  },
  {
    path: "/connections",
    title: "People",
    description: "Look up anyone in your LinkedIn network: their job, country, city and email, and how sure each fact is.",
    icon: <TeamOutlined />,
    group: "Network",
  },
  {
    path: "/companies",
    title: "Companies",
    description: "Where your connections work: find who you know at a company, and what it does.",
    icon: <ApartmentOutlined />,
    group: "Network",
  },
  {
    path: "/founders",
    title: "Founders",
    description: "Startup founders worth knowing: what they build, how you could be useful, and how to start.",
    icon: <RocketOutlined />,
    group: "Network",
  },
  {
    path: "/opportunities",
    title: "Opportunities",
    description: "Track every job or lead: what you saved, where you applied and how far it got, with the resume you sent.",
    icon: <SolutionOutlined />,
    group: "Career and content",
  },
  {
    path: "/saved-posts",
    title: "Saved",
    description: "Your saved LinkedIn posts, shown like on LinkedIn, plus links, notes and research you kept.",
    icon: <BookOutlined />,
    group: "Career and content",
  },
  {
    path: "/content",
    title: "Content",
    description: "Plan, write and review your own LinkedIn posts week by week. Nothing goes out without your approval.",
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
    description: "Imports, how ConnectIQ sorts people into categories, the optional AI assistant, and your account.",
    icon: <SettingOutlined />,
    group: null,
  },
  {
    path: "/integrations",
    title: "Integrations",
    description: "What ConnectIQ is connected to, whether it's working, and what each connection can and can't do.",
    icon: <ApiOutlined />,
    group: null,
  },
  {
    path: "/setup",
    title: "Setup guide",
    description: "Bring in your LinkedIn data and fill in what LinkedIn leaves out, one step at a time.",
    icon: <CompassOutlined />,
    group: null,
  },
  // Tabs of the pages above: their line shows at the top of the tab.
  {
    path: "/work",
    title: "All tasks",
    description: "Your own tasks and reminders, and the next step of each application: overdue, due today and coming up.",
    icon: <CheckSquareOutlined />,
    group: null,
  },
  {
    path: "/inbox",
    title: "Chats",
    description: "Read your LinkedIn chats, one per person, with the messages you logged here. LinkedIn chats are as new as your last archive import.",
    icon: <CommentOutlined />,
    group: null,
  },
  {
    path: "/outreach-drafts",
    title: "Outreach",
    description: "Messages you're preparing or have sent: approve a draft, send it yourself, then mark it sent. ConnectIQ never sends one or nags you to write again.",
    icon: <SendOutlined />,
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
