import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Checkbox, Col, InputNumber, Progress, Row, Space, Statistic, Typography } from "antd";
import { useEffect, useState } from "react";

import { ApiError, api } from "../../api/client";
import type { ResearchInput } from "../../api/types";
import { useDebounced } from "../../lib/useDebounced";
import { SectionTitle } from "../../components/PageHeader";

const ACTIVE = new Set(["queued", "processing"]);

function plural(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString()} ${n === 1 ? one : many}`;
}

function pct(n: number, of: number): string {
  return of ? `${Math.round((100 * n) / of)}%` : "0%";
}

/** What's known about countries and companies, and the two ways to fill in more. */
export function ResearchPanel() {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [input, setInput] = useState<ResearchInput>({ limit: 300, min_people: 2, use_web: false, redo: false });
  const debounced = useDebounced(input, 300);

  const status = useQuery({
    queryKey: ["enrichment-status"],
    queryFn: api.enrichmentStatus,
    refetchInterval: (q) => (q.state.data?.latest_run && ACTIVE.has(q.state.data.latest_run.status) ? 3000 : false),
  });
  const estimate = useQuery({
    queryKey: ["enrichment-estimate", debounced],
    queryFn: () => api.researchEstimate(debounced),
  });
  const run = status.data?.latest_run ?? null;
  const running = !!run && ACTIVE.has(run.status);

  // When a run finishes, the company list and rankings have new data.
  const [wasRunning, setWasRunning] = useState(false);
  useEffect(() => {
    if (wasRunning && !running) {
      qc.invalidateQueries({ queryKey: ["company-list"] });
      qc.invalidateQueries({ queryKey: ["enrichment-estimate"] });
    }
    setWasRunning(running);
  }, [running, wasRunning, qc]);

  const detect = useMutation({
    mutationFn: api.detectCountries,
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["enrichment-status"] });
      qc.invalidateQueries({ queryKey: ["company-list"] });
      qc.invalidateQueries({ queryKey: ["contacts"] });
      message.success(
        `Found a headquarters country in ${r.companies_found} company names` +
          (r.people_removed ? `, and removed ${r.people_removed} old guesses of people's countries.` : "."),
      );
    },
    onError: (e) => message.error(e instanceof ApiError ? e.message : "That didn't work."),
  });
  const start = useMutation({
    mutationFn: () => api.startResearch(input),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["enrichment-status"] }),
    onError: (e) => message.error(e instanceof ApiError ? e.message : "Research couldn't start."),
  });
  const stop = useMutation({
    mutationFn: (id: string) => api.stopResearch(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["enrichment-status"] }),
  });

  const c = status.data?.coverage;
  const e = estimate.data;
  return (
    <Card size="small" className="section" title={<SectionTitle title={"Fill in countries and company details"} description="Looks up where people are and what companies do from public sources. Facts you entered are never overwritten." />} loading={status.isPending}>
      {status.isError && <Alert type="error" showIcon message="Coverage couldn't be loaded." />}
      {c && (
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Row gutter={[16, 16]}>
            <Col xs={12} md={6}>
              <Statistic title="People with a country" value={c.contacts_with_country} suffix={`/ ${c.contacts}`} />
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="Companies researched" value={c.companies_researched} suffix={`/ ${c.companies}`} />
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="People whose company industry is known" value={pct(c.people_with_company_industry, c.contacts)} />
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="People whose company HQ is known" value={pct(c.people_with_company_hq, c.contacts)} />
            </Col>
          </Row>

          <Space direction="vertical" size={4}>
            <Typography.Text strong>Countries in company names</Typography.Text>
            <Typography.Text type="secondary">
              Reads names like "Telenor Pakistan" as where that company is. Free, no AI. Saved as a guess you can correct.
              It never sets a person's country: those come only from their public profile, research or you.
            </Typography.Text>
            <Button onClick={() => detect.mutate()} loading={detect.isPending} style={{ alignSelf: "start" }}>
              Find countries in company names
            </Button>
          </Space>

          <Space direction="vertical" size={8} style={{ width: "100%" }}>
            <Typography.Text strong>Company research</Typography.Text>
            <Typography.Text type="secondary">
              Industry, headquarters country, website and size for the companies most of your connections work at. Only
              company names are sent to the AI, never people. Answers show as guesses until you confirm them on a company's
              page.
            </Typography.Text>
            {!c.ai_ready && (
              <Alert type="warning" showIcon message="Company research needs the assistant's AI provider. Set ASSIST_PROVIDER and its key in .env." />
            )}
            {running && run ? (
              <Space direction="vertical" style={{ width: "100%" }}>
                <Progress percent={run.total ? Math.round((100 * run.processed) / run.total) : 0} />
                <Typography.Text type="secondary">
                  {run.processed} of {run.total} companies; {run.updated} with an answer so far. {run.model_calls} AI calls
                  {run.use_web ? `, ${run.searches} web searches` : ""}.
                </Typography.Text>
                <Button danger onClick={() => stop.mutate(run.id)} loading={stop.isPending} style={{ alignSelf: "start" }}>
                  Stop
                </Button>
              </Space>
            ) : (
              <>
                <Space wrap align="center">
                  <span>Research up to</span>
                  <InputNumber min={1} max={2000} value={input.limit} onChange={(v) => setInput({ ...input, limit: v ?? 1 })} />
                  <span>companies with at least</span>
                  <InputNumber min={1} max={1000} value={input.min_people} onChange={(v) => setInput({ ...input, min_people: v ?? 1 })} />
                  <span>of your connections</span>
                </Space>
                <Checkbox checked={input.use_web} disabled={!c.web_ready} onChange={(ev) => setInput({ ...input, use_web: ev.target.checked })}>
                  Also check each company on the web, with the page as evidence (1 search each){c.web_ready ? "" : ": needs a Tavily key"}
                </Checkbox>
                <Checkbox checked={input.redo} onChange={(ev) => setInput({ ...input, redo: ev.target.checked })}>
                  Include companies researched before
                </Checkbox>
                {e && (
                  <Typography.Text>
                    {e.companies
                      ? `${plural(e.companies, "company", "companies")}, where ${plural(e.people, "connection")} of yours work: about ${plural(e.model_calls, "AI call")}${e.searches ? ` and ${plural(e.searches, "web search", "web searches")}` : ""}.`
                      : "Nothing to research with these settings."}
                  </Typography.Text>
                )}
                <Button
                  type="primary"
                  disabled={!c.ai_ready || !e?.companies}
                  loading={start.isPending}
                  onClick={() => start.mutate()}
                  style={{ alignSelf: "start" }}
                >
                  Start research
                </Button>
                {run && !running && (
                  <Typography.Text type={run.status === "completed" ? "secondary" : "warning"}>
                    Last run: {run.status === "completed" ? "finished" : run.status}, {run.processed} of {plural(run.total, "company", "companies")},{" "}
                    {run.updated} with an answer.{run.error_message ? ` ${run.error_message}` : ""}
                  </Typography.Text>
                )}
              </>
            )}
          </Space>
        </Space>
      )}
    </Card>
  );
}
