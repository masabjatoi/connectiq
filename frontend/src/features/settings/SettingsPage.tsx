import { useQuery } from "@tanstack/react-query";
import { Alert, Card, Descriptions, Empty, Skeleton, Space, Tabs, Tag, Tooltip, Typography } from "antd";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { api } from "../../api/client";
import { RulesTab } from "../workspace/RulesTab";
import { PageHeader } from "../../components/PageHeader";

/** Your classification rules and categories. Previews use your latest connections import. */
/** "45 s", "3 min", "2 h". */
function formatWait(seconds: number): string {
  if (seconds < 60) return `${seconds} s`;
  if (seconds < 3600) return `${Math.ceil(seconds / 60)} min`;
  return `${Math.round(seconds / 3600)} h`;
}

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
        <Descriptions.Item label="Models">
          {s.models.length === 0 ? (
            "None"
          ) : (
            <Space direction="vertical" size={4}>
              {s.models.map((m, i) => (
                <Space key={`${m.provider}:${m.model}`} size={8} wrap>
                  <Typography.Text type="secondary" style={{ fontVariantNumeric: "tabular-nums" }}>
                    {i === 0 ? "Main" : `Fallback ${i}`}
                  </Typography.Text>
                  <span>
                    {m.provider} · {m.model}
                  </span>
                  {m.resting_seconds > 0 ? (
                    <Tooltip title="It failed lately (for example its free quota ran out), so the others are tried first until then.">
                      <Tag color="orange">Resting {formatWait(m.resting_seconds)}</Tag>
                    </Tooltip>
                  ) : (
                    <Tag color="green">Ready</Tag>
                  )}
                </Space>
              ))}
            </Space>
          )}
        </Descriptions.Item>
      </Descriptions>
      <Typography.Text type="secondary">
        When a model fails (its free quota is used up, it's down or too slow), the next one answers the same request, so
        you don't have to wait. Set the order with ASSIST_FALLBACKS in the server's <code>.env</code> file; keys
        (GROQ_API_KEY, TAVILY_API_KEY and any other provider's) are set there too, never in the browser. Everything else
        in ConnectIQ works without them.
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
      <PageHeader path="/settings" />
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
