import { useQuery } from "@tanstack/react-query";
import { Alert, Card, Descriptions, Empty, Skeleton, Space, Tabs, Tag, Typography } from "antd";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { api } from "../../api/client";
import { RulesTab } from "../workspace/RulesTab";

/** Your classification rules and categories. Previews use your latest connections import. */
function RulesSettings() {
  const navigate = useNavigate();
  const categories = useQuery({ queryKey: ["categories"], queryFn: api.categories, staleTime: Infinity });
  const levels = useQuery({ queryKey: ["seniority-levels"], queryFn: api.seniorityLevels, staleTime: Infinity });
  const batches = useQuery({ queryKey: ["import-batches"], queryFn: api.importBatches });
  const latestJobId = batches.data?.find((b) => b.kind === "connections" && b.status === "applied" && b.job_id)?.job_id ?? null;
  const job = useQuery({
    queryKey: ["job", latestJobId],
    queryFn: () => api.job(latestJobId!),
    enabled: !!latestJobId,
    refetchInterval: (q) => (q.state.data?.rules_current === false ? 1500 : false),
  });
  if (batches.isPending || (latestJobId && job.isPending)) return <Skeleton active />;
  if (!latestJobId || !job.data) {
    return (
      <Empty description="Rules are previewed against your connections. Import a connections file first.">
        <Link to="/?import=csv">Import data</Link>
      </Empty>
    );
  }
  return (
    <RulesTab
      job={job.data}
      categories={categories.data ?? []}
      levels={levels.data ?? []}
      onShowTitle={(title) => navigate(`/connections?q=${encodeURIComponent(title)}`)}
    />
  );
}

function AssistantSettings() {
  const status = useQuery({ queryKey: ["assist-status"], queryFn: api.assistStatus });
  if (status.isPending) return <Skeleton active />;
  if (status.isError) return <Alert type="error" showIcon message="The assistant's status couldn't be loaded." />;
  const s = status.data;
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <Descriptions size="small" bordered column={1}>
        <Descriptions.Item label="Chat">{s.chat ? <Tag color="green">On</Tag> : <Tag>Off</Tag>}</Descriptions.Item>
        <Descriptions.Item label="Research">{s.research ? <Tag color="green">On</Tag> : <Tag>Off</Tag>}</Descriptions.Item>
        <Descriptions.Item label="Provider and model">{s.provider ? `${s.provider} · ${s.model ?? ""}` : "None"}</Descriptions.Item>
      </Descriptions>
      <Typography.Text type="secondary">
        Keys are set in the server's <code>.env</code> file (GROQ_API_KEY, TAVILY_API_KEY), never in the browser. Everything else in ConnectIQ works without them.
      </Typography.Text>
    </Space>
  );
}

/** Settings only: how ConnectIQ classifies people, and the optional assistant. Imports live on the Dashboard. */
export function SettingsPage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "assistant" ? "assistant" : "rules";
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Typography.Title level={3} style={{ margin: 0 }}>
        Settings
      </Typography.Title>
      <Card size="small">
        <Tabs
          activeKey={tab}
          onChange={(key) => setParams(key === "rules" ? {} : { tab: key }, { replace: true })}
          items={[
            { key: "rules", label: "Rules and categories", children: <RulesSettings /> },
            { key: "assistant", label: "Assistant and research", children: <AssistantSettings /> },
          ]}
        />
      </Card>
    </Space>
  );
}
