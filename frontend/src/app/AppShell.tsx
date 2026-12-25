import { DownOutlined, LogoutOutlined, MenuFoldOutlined, MenuOutlined, MenuUnfoldOutlined, SettingOutlined, UserOutlined } from "@ant-design/icons";
import { ApiOutlined, CompassOutlined, IdcardOutlined } from "@ant-design/icons";
import { Button, Drawer, Dropdown, Grid, Menu, Tooltip, Typography } from "antd";
import type { MenuProps } from "antd";
import { useEffect, useRef, useState } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";

import { GlobalSearch } from "../features/activity/GlobalSearch";
import { EmailNotice } from "../features/auth/EmailConfirmation";
import { LiveUpdates } from "./LiveUpdates";
import { NAV, NAV_GROUPS, activeNav } from "./pages";

export { activeNav, NAV } from "./pages";

/** The element the page scrolls in (not the window): tables with sticky headers and popups attach to it. */
export const MAIN_SCROLL_ID = "app-main";
export const mainScroller = (): HTMLElement => document.getElementById(MAIN_SCROLL_ID) ?? document.body;

const SIDER_WIDTH = 232;
const SIDER_COLLAPSED = 64;
const HEADER_HEIGHT = 56;
const COLLAPSED_KEY = "connectiq.sider.collapsed";

function Brand({ short }: { short: boolean }) {
  return (
    <div className="shell-brand" style={{ height: HEADER_HEIGHT }}>
      <span className="shell-mark" aria-hidden>
        CQ
      </span>
      {!short && <span className="shell-name">ConnectIQ</span>}
    </div>
  );
}

// Grouped by what you're doing: today's work, your network, your career and posts, looking back. Settings is in the account menu.
function navItems(collapsed: boolean): MenuProps["items"] {
  return NAV_GROUPS.filter((g) => g !== "Account").map((group) => {
    const pages = NAV.filter((n) => n.group === group);
    const children = pages.map((n) => ({
      key: n.path,
      icon: n.icon,
      label: collapsed ? (
        n.title
      ) : (
        <Tooltip title={n.description} placement="right" mouseEnterDelay={0.6}>
          <span>{n.title}</span>
        </Tooltip>
      ),
    }));
    return collapsed ? { type: "group" as const, key: group, label: null, children } : { type: "group" as const, key: group, label: group, children };
  });
}

function Nav({ collapsed, onGo }: { collapsed?: boolean; onGo: (path: string) => void }) {
  const location = useLocation();
  return (
    <Menu
      mode="inline"
      inlineCollapsed={collapsed}
      selectedKeys={[activeNav(location.pathname)]}
      items={navItems(!!collapsed)}
      onClick={({ key }) => onGo(key)}
      className="shell-menu"
    />
  );
}

export function AppShell({ userId, email, onSignOut, signingOut }: { userId: string; email: string; onSignOut: () => void; signingOut: boolean }) {
  const navigate = useNavigate();
  const location = useLocation();
  const screens = Grid.useBreakpoint();
  const desktop = screens.lg ?? true; // before the first measure, assume a desktop so nothing jumps
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSED_KEY) === "1");
  const [drawer, setDrawer] = useState(false);
  const main = useRef<HTMLElement>(null);

  // A new page starts at its top; the sidebar keeps its own scroll position.
  useEffect(() => {
    main.current?.scrollTo({ top: 0 });
    setDrawer(false);
  }, [location.pathname]);

  const toggle = () =>
    setCollapsed((c) => {
      localStorage.setItem(COLLAPSED_KEY, c ? "0" : "1");
      return !c;
    });

  return (
    <div className="shell">
      <LiveUpdates userId={userId} />
      {desktop && (
        <aside className="shell-sider" style={{ width: collapsed ? SIDER_COLLAPSED : SIDER_WIDTH }} aria-label="Main navigation">
          <Brand short={collapsed} />
          <nav className="shell-sider-scroll">
            <Nav collapsed={collapsed} onGo={navigate} />
          </nav>
          <button type="button" className="shell-collapse" onClick={toggle} aria-label={collapsed ? "Expand the menu" : "Collapse the menu"}>
            {collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
            {!collapsed && <span>Collapse</span>}
          </button>
        </aside>
      )}
      {!desktop && (
        <Drawer
          placement="left"
          open={drawer}
          onClose={() => setDrawer(false)}
          width={SIDER_WIDTH + 16}
          closable={false}
          styles={{ body: { padding: 0, display: "flex", flexDirection: "column" } }}
        >
          <Brand short={false} />
          <nav className="shell-sider-scroll" aria-label="Main navigation">
            <Nav onGo={navigate} />
          </nav>
        </Drawer>
      )}
      <div className="shell-body">
        <header className="shell-header" style={{ height: HEADER_HEIGHT }}>
          {!desktop && <Button type="text" icon={<MenuOutlined />} aria-label="Open the menu" onClick={() => setDrawer(true)} />}
          <div className="shell-search">
            <GlobalSearch />
          </div>
          <Dropdown
            trigger={["click"]}
            placement="bottomRight"
            menu={{
              items: [
                { key: "email", label: <Typography.Text type="secondary">{email}</Typography.Text>, disabled: true },
                { type: "divider" },
                { key: "/settings?tab=account", icon: <IdcardOutlined />, label: "Your account" },
                { key: "/settings", icon: <SettingOutlined />, label: "Settings and imports" },
                { key: "/integrations", icon: <ApiOutlined />, label: "Integrations" },
                { key: "/setup", icon: <CompassOutlined />, label: "Setup guide" },
                { key: "signout", icon: <LogoutOutlined />, label: "Sign out", disabled: signingOut },
              ],
              onClick: ({ key }) => (key === "signout" ? onSignOut() : navigate(key)),
            }}
          >
            <Button className="shell-account" icon={<UserOutlined />} loading={signingOut} aria-label="Account and settings">
              {screens.md && (
                <span className="shell-account-email">
                  {email} <DownOutlined style={{ fontSize: 10 }} />
                </span>
              )}
            </Button>
          </Dropdown>
        </header>
        <main id={MAIN_SCROLL_ID} ref={main} className="shell-main">
          <div className="shell-content" style={{ padding: desktop ? 24 : 12 }}>
            <EmailNotice />
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
