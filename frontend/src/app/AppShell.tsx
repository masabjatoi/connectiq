import {
  ApartmentOutlined,
  BarChartOutlined,
  BookOutlined,
  CheckSquareOutlined,
  HistoryOutlined,
  CalendarOutlined,
  DashboardOutlined,
  FlagOutlined,
  MessageOutlined,
  ProfileOutlined,
  SettingOutlined,
  SolutionOutlined,
  TeamOutlined,
} from "@ant-design/icons";
import { Button, Grid, Layout, Menu, Space, Typography } from "antd";
import type { ReactNode } from "react";
import { useState } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";

import { GlobalSearch } from "../features/activity/GlobalSearch";

export interface NavItem {
  path: string;
  label: string;
  icon: ReactNode;
}

// The order of the product: what you do daily first, configuration last.
export const NAV: NavItem[] = [
  { path: "/", label: "Dashboard", icon: <DashboardOutlined /> },
  { path: "/priorities", label: "Daily Priorities", icon: <FlagOutlined /> },
  { path: "/work", label: "My Work", icon: <CheckSquareOutlined /> },
  { path: "/connections", label: "Connections", icon: <TeamOutlined /> },
  { path: "/companies", label: "Companies", icon: <ApartmentOutlined /> },
  { path: "/opportunities", label: "Opportunities", icon: <SolutionOutlined /> },
  { path: "/outreach", label: "Outreach CRM", icon: <MessageOutlined /> },
  { path: "/follow-ups", label: "Follow-ups", icon: <CalendarOutlined /> },
  { path: "/activity", label: "Activity", icon: <HistoryOutlined /> },
  { path: "/saved-posts", label: "Saved Posts", icon: <BookOutlined /> },
  { path: "/career", label: "Career & Resume", icon: <ProfileOutlined /> },
  { path: "/analytics", label: "Analytics", icon: <BarChartOutlined /> },
  { path: "/settings", label: "Settings", icon: <SettingOutlined /> },
];

/** The menu entry a path belongs to: the longest matching prefix ("/connections/123" is Connections). */
export function activeNav(pathname: string): string {
  const match = NAV.filter((n) => (n.path === "/" ? pathname === "/" : pathname === n.path || pathname.startsWith(`${n.path}/`)))
    .sort((a, b) => b.path.length - a.path.length)[0];
  return match?.path ?? "/";
}

export function AppShell({ email, onSignOut, signingOut }: { email: string; onSignOut: () => void; signingOut: boolean }) {
  const navigate = useNavigate();
  const location = useLocation();
  const screens = Grid.useBreakpoint();
  const [collapsed, setCollapsed] = useState(false);
  const narrow = !screens.lg;

  return (
    <Layout style={{ minHeight: "100vh" }}>
      <Layout.Sider
        theme="light"
        collapsible
        collapsed={narrow || collapsed}
        onCollapse={setCollapsed}
        breakpoint="lg"
        width={220}
        style={{ borderRight: "1px solid #eee" }}
      >
        <div style={{ padding: "16px 20px", fontWeight: 600, fontSize: 18 }}>{narrow || collapsed ? "CQ" : "ConnectIQ"}</div>
        <Menu
          mode="inline"
          selectedKeys={[activeNav(location.pathname)]}
          items={NAV.map((n) => ({ key: n.path, icon: n.icon, label: n.label }))}
          onClick={({ key }) => navigate(key)}
          style={{ borderInlineEnd: "none" }}
        />
      </Layout.Sider>
      <Layout>
        <Layout.Header
          style={{ background: "#fff", borderBottom: "1px solid #eee", display: "flex", alignItems: "center", justifyContent: "space-between", gap: 16, padding: "0 24px" }}
        >
          <GlobalSearch />
          <Space>
            <Typography.Text type="secondary">{email}</Typography.Text>
            <Button onClick={onSignOut} loading={signingOut}>
              Sign out
            </Button>
          </Space>
        </Layout.Header>
        <Layout.Content style={{ padding: narrow ? 12 : 24, maxWidth: 1400, width: "100%", margin: "0 auto" }}>
          <Outlet />
        </Layout.Content>
      </Layout>
    </Layout>
  );
}
