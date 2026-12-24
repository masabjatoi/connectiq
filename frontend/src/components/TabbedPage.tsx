import { Tabs } from "antd";
import type { ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import { InTabContext, PageHeader } from "./PageHeader";

export interface PageTab {
  key: string;
  label: string;
  content: ReactNode;
}

/**
 * One page made of several views. The open tab lives in the address (?tab=), so a tab can be linked to and survives a
 * reload; the first tab has no parameter. Each tab's own header shows only its line and its buttons.
 */
export function TabbedPage({ path, tabs, extra }: { path: string; tabs: PageTab[]; extra?: ReactNode }) {
  const [params, setParams] = useSearchParams();
  const first = tabs[0]?.key ?? "";
  const asked = params.get("tab");
  const active = tabs.some((t) => t.key === asked) ? (asked as string) : first;
  const open = (key: string) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (key === first) next.delete("tab");
        else next.set("tab", key);
        return next;
      },
      { replace: false },
    );
  return (
    <div className="page-stack">
      <PageHeader path={path} extra={extra} />
      <Tabs
        className="page-tabs"
        activeKey={active}
        onChange={open}
        destroyInactiveTabPane
        items={tabs.map((t) => ({
          key: t.key,
          label: t.label,
          children: <InTabContext.Provider value>{t.content}</InTabContext.Provider>,
        }))}
      />
    </div>
  );
}
