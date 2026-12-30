import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Card, Col, Form, Input, InputNumber, Progress, Row, Select, Space } from "antd";
import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";

import { api } from "../../api/client";
import { SectionTitle } from "../../components/PageHeader";
import { count } from "../../lib/plural";
import { directoryLink } from "./filters";
import { choices, errorText, useFounderOptions } from "./shared";
import type { FounderRun } from "./types";

const going = (r?: FounderRun) => r?.status === "queued" || r?.status === "processing";

function outcome(r: FounderRun): string {
  if (r.kind === "founder_discovery") {
    const added = Number(r.summary.added ?? 0);
    return `${count(added, "new founder")} added from ${r.processed} of ${r.total} searches.`;
  }
  return `${r.processed} of ${r.total} done: ${r.updated} with enough evidence, ${r.unknown} without.`;
}

function RunCard({ run }: { run: FounderRun }) {
  const client = useQueryClient();
  const stop = useMutation({
    mutationFn: () => api.stopResearch(run.id),
    onSettled: () => client.invalidateQueries({ queryKey: ["founders"] }),
  });
  return (
    <div className="founder-run">
      <Progress percent={run.total ? Math.round((run.processed / run.total) * 100) : 0} size="small" status={going(run) ? "active" : run.status === "completed" ? "success" : "normal"} />
      <div className="founder-toolbar">
        <span className="founder-quiet">{outcome(run)}</span>
        {going(run) && (
          <Button size="small" onClick={() => stop.mutate()} loading={stop.isPending}>
            Stop
          </Button>
        )}
      </div>
      {run.error_message && <Alert type="warning" showIcon message={run.error_message} description="Everything found so far is kept. Start again to continue." />}
    </div>
  );
}

export function FounderFind() {
  const client = useQueryClient();
  const { message } = AntApp.useApp();
  const options = useFounderOptions();
  const [find] = Form.useForm<{ place: string; sector?: string }>();
  const [pick] = Form.useForm<{ segment?: string; limit: number }>();
  const segment = Form.useWatch("segment", pick);
  const limit = Form.useWatch("limit", pick) ?? 10;
  const runs = useQuery({ queryKey: ["founders", "runs"], queryFn: api.founderRuns, refetchInterval: (q) => (q.state.data?.some(going) ? 4000 : false) });
  const research = runs.data?.find((r) => r.kind === "founder_research");
  const discovery = runs.data?.find((r) => r.kind === "founder_discovery");
  const busy = going(research) || going(discovery);
  // When a run ends, everything it changed is loaded again.
  const wasBusy = useRef(false);
  useEffect(() => {
    if (wasBusy.current && !busy) void client.invalidateQueries({ queryKey: ["founders"] });
    wasBusy.current = busy;
  }, [busy, client]);
  const estimate = useQuery({
    queryKey: ["founders", "estimate", segment, limit],
    queryFn: () => api.estimateFounderResearch({ segment, limit }),
  });
  const started = {
    onSuccess: () => {
      message.success("Started. You can leave this page.");
      void client.invalidateQueries({ queryKey: ["founders"] });
    },
    onError: (e: unknown) => message.error(errorText(e, "That couldn't start.")),
  };
  const start = useMutation({ mutationFn: () => api.startFounderResearch({ segment, limit }), ...started });
  const discover = useMutation({ mutationFn: api.discoverFounders, ...started });
  const e = estimate.data;
  const ready = !e || (e.ai_ready && e.web_ready);
  return (
    <div className="page-stack">
      {!ready && <Alert type="warning" showIcon message="Research needs an AI provider and a Tavily web search key in .env." />}
      <Row gutter={[16, 16]}>
        <Col xs={24} xl={12}>
          <Card className="section" title={<SectionTitle title="Find new startups" description="Searches public pages for startup founders you aren't connected to." />}>
            <Form form={find} layout="vertical" onFinish={(v) => discover.mutate({ place: v.place.trim(), sector: v.sector?.trim() || undefined })}>
              <Form.Item name="place" label="City or country" rules={[{ required: true, whitespace: true, min: 2, message: "Enter a city or country." }]}>
                <Input maxLength={80} placeholder="Lahore" />
              </Form.Item>
              <Form.Item name="sector" label="Field (optional)">
                <Input maxLength={80} placeholder="Fintech, logistics, healthtech" />
              </Form.Item>
              <Button type="primary" htmlType="submit" loading={discover.isPending} disabled={busy || !ready}>
                Find startups
              </Button>
            </Form>
            <p className="founder-quiet founder-foot">
              Uses 4 web searches. Only founders a public page names are added, and never as connections.{" "}
              <Link to={directoryLink({ connected: "false" })}>See those found so far</Link>
            </p>
            {discovery && <RunCard run={discovery} />}
          </Card>
        </Col>
        <Col xs={24} xl={12}>
          <Card className="section" title={<SectionTitle title="Research founders" description="Reads public pages about each founder and company, and saves only what those pages say." />}>
            <Form form={pick} layout="vertical" initialValues={{ limit: 10 }} onFinish={() => start.mutate()}>
              <Space wrap align="start" size="middle">
                <Form.Item name="segment" label="Where they live">
                  <Select allowClear placeholder="Pakistan and England first" style={{ width: 240 }} options={choices(options.data?.segments)} />
                </Form.Item>
                <Form.Item name="limit" label="How many">
                  <InputNumber min={1} max={50} />
                </Form.Item>
              </Space>
              <div>
                <Button type="primary" htmlType="submit" loading={start.isPending} disabled={busy || !ready || !e?.founders}>
                  Research
                </Button>
              </div>
            </Form>
            <p className="founder-quiet founder-foot">
              {e
                ? e.founders
                  ? `Next up: ${count(e.founders, "founder")} you haven't written to. Uses about ${count(e.searches, "web search", "web searches")} and ${count(e.model_calls, "AI call")}.`
                  : "Nobody left to research with this choice."
                : "Counting."}{" "}
              To choose people yourself, select them in the directory.
            </p>
            {research && <RunCard run={research} />}
          </Card>
        </Col>
      </Row>
    </div>
  );
}
