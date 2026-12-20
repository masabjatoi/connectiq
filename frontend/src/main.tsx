import "antd/dist/reset.css";
import "./styles.css";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App as AntApp, ConfigProvider } from "antd";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ConfigProvider
      theme={{
        // One accent, a quiet neutral ramp, one radius scale. Every page takes these instead of its own values.
        token: {
          colorPrimary: "#1f5fbf",
          colorInfo: "#1f5fbf",
          colorBgLayout: "#f5f6f8",
          colorBorderSecondary: "rgba(16, 24, 40, 0.08)",
          colorText: "rgba(16, 24, 40, 0.92)",
          colorTextSecondary: "rgba(16, 24, 40, 0.62)",
          borderRadius: 8,
          borderRadiusSM: 6,
          fontFamily:
            "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif",
          fontSize: 14,
        },
        components: {
          Menu: { itemHeight: 36, itemMarginBlock: 2, itemMarginInline: 8, itemBorderRadius: 8, itemSelectedBg: "#eaf1fb", iconSize: 16 },
          Card: { headerFontSize: 15 },
          Table: { headerBg: "#f8f9fb", headerColor: "rgba(16, 24, 40, 0.62)", rowHoverBg: "#f7f9fc" },
          Typography: { titleMarginBottom: 0 },
        },
      }}
    >
      <AntApp>
        <QueryClientProvider client={queryClient}>
          <App />
        </QueryClientProvider>
      </AntApp>
    </ConfigProvider>
  </StrictMode>,
);
