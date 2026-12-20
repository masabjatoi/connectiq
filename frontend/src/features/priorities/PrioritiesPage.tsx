import { DislikeOutlined, LikeOutlined, ReloadOutlined, ThunderboltOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Card, Checkbox, Col, Empty, Form, Input, Row, Segmented, Select, Skeleton, Space, Table, Tag, Tooltip, Typography } from "antd";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, api } from "../../api/client";
import type { Confidence, DayObjective, DayObjectiveInput, RankedContact, ScoreRun } from "../../api/types";
import { localDate } from "../../lib/dates";
import { useDebounced } from "../../lib/useDebounced";
import { StartOutreachButton } from "../outreach/StartOutreachButton";
import { CountryCell } from "./CountryCell";
import { RankingProfileLookup } from "./ProfileLookup";
import { CONFIDENCE_COLOR, ScoreExplanation, scoreColor } from "./ScoreExplanation";
import { count } from "../../lib/plural";
import { PageHeader, SectionTitle } from "../../components/PageHeader";

const COMPANY_TYPES = [
  { value: "startup", label: "Startups" },
  { value: "small_business", label: "Small businesses" },
  { value: "mid_size", label: "Mid-size companies" },
  { value: "enterprise", label: "Enterprises" },
  { value: "agency", label: "Agencies" },
];
const WORK = [
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "on_site", label: "On site" },
  { value: "any", label: "Any" },
];
const SORTS = [
  { value: "score", label: "Score" },
  { value: "fit", label: "Objective fit" },
  { value: "opportunity", label: "Opportunity" },
  { value: "relationship", label: "Relationship" },
  { value: "evidence", label: "Evidence" },
  { value: "last_message", label: "Last message" },
];

function toInput(d: DayObjective): DayObjectiveInput {
  return {
    primary_objective: d.primary_objective,
    secondary_objective: d.secondary_objective,
    countries: d.countries,
    industries: d.industries,
    company_types: d.company_types,
    work_arrangement: d.work_arrangement,
    notes: d.notes,
  };
}

function runSummary(runs: ScoreRun[], label: (key: string) => string): string {
  return runs
    .map((r) => `${label(r.objective_key)}: ${r.candidates.toLocaleString()} people considered, ${r.rescored.toLocaleString()} scored, ${r.unchanged.toLocaleString()} unchanged`)
    .join(". ");
}

function RankingTable({ objective, label, targets }: { objective: string; label: string; targets: string[] }) {
  const [page, setPage] = useState(1);
  // Your target countries filter the list exactly; you can change them here for a look without re-ranking.
  const [countries, setCountries] = useState<string[]>(targets);
  const [unknownCountry, setUnknownCountry] = useState(false);
  const targetsKey = targets.join("|");
  useEffect(() => setCountries(targets), [targetsKey]);
  const facets = useQuery({ queryKey: ["contact-facets"], queryFn: api.contactFacets, staleTime: 60_000 });
  const countryOptions = (facets.data?.countries ?? []).map((c) => ({ value: c.name, label: c.name, count: c.count, search: `${c.name} ${c.code}` }));
  const [search, setSearch] = useState("");
  const q = useDebounced(search, 300);
  const [confidence, setConfidence] = useState<Confidence | undefined>();
  const [missing, setMissing] = useState<string | undefined>();
  const [sort, setSort] = useState("score");
  useEffect(() => setPage(1), [objective, q, confidence, missing, sort, countries, unknownCountry]);
  const ranking = useQuery({
    queryKey: ["ranking", objective, page, q, confidence, missing, sort, countries, unknownCountry],
    queryFn: () =>
      api.ranking({
        objective,
        page,
        page_size: 25,
        q,
        confidence,
        missing,
        sort,
        order: "desc",
        country: countries,
        unknown_country: countries.length > 0 && unknownCountry,
      }),
    placeholderData: (prev) => prev,
  });
  const queryClient = useQueryClient();
  const judge = useMutation({
    mutationFn: ({ id, label }: { id: string; label: "relevant" | "not_relevant" | null }) => api.setFeedback(objective, id, label),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["ranking"] });
      void queryClient.invalidateQueries({ queryKey: ["evaluation"] });
    },
  });
  const r = ranking.data;
  if (ranking.isPending) return <Skeleton active />;
  if (ranking.isError) return <Alert type="error" showIcon message="The ranking couldn't be loaded." />;
  if (!r?.last_run) {
    return <Empty description={`No ranking yet for ${label.toLowerCase()}. Save your objective to score your contacts.`} />;
  }
  const missingOptions = Object.entries(r.missing_counts)
    .sort((a, b) => b[1] - a[1])
    .map(([field, n]) => ({ value: field, label: `${field} (${n.toLocaleString()})` }));
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Space wrap>
        <Input.Search allowClear placeholder="Search name, title or company" value={search} onChange={(e) => setSearch(e.target.value)} style={{ width: 260 }} />
        <Select
          mode="multiple"
          allowClear
          showSearch
          placeholder="Any country"
          aria-label="Country"
          style={{ minWidth: 200 }}
          value={countries}
          loading={facets.isLoading}
          options={countryOptions}
          optionFilterProp="search"
          optionRender={(o) => (
            <Space style={{ width: "100%", justifyContent: "space-between" }}>
              <span>{o.label}</span>
              {o.data.count > 0 && <Typography.Text type="secondary">{o.data.count}</Typography.Text>}
            </Space>
          )}
          maxTagCount="responsive"
          onChange={(v: string[]) => setCountries(v)}
        />
        {countries.length > 0 && (
          <Checkbox checked={unknownCountry} onChange={(e) => setUnknownCountry(e.target.checked)}>
            Also people with no known country
          </Checkbox>
        )}
        <Select
          allowClear
          placeholder="Confidence"
          style={{ width: 150 }}
          value={confidence}
          onChange={setConfidence}
          options={[
            { value: "high", label: "High confidence" },
            { value: "medium", label: "Medium confidence" },
            { value: "low", label: "Low confidence" },
          ]}
        />
        <Select allowClear placeholder="Missing information" style={{ width: 230 }} value={missing} onChange={setMissing} options={missingOptions} />
        <Select style={{ width: 170 }} value={sort} onChange={setSort} options={SORTS.map((s) => ({ ...s, label: `Sort: ${s.label}` }))} />
      </Space>
      <RankingProfileLookup objective={objective} />
      {missing && (
        <Alert
          type="info"
          showIcon
          message={`${r.total.toLocaleString()} of the people ranked for this objective are missing ${missing}, best-ranked first. Filling it in for the top of this list helps most.`}
        />
      )}
      <Table<RankedContact>
        rowKey="contact_id"
        size="middle"
        loading={ranking.isFetching}
        dataSource={r.items}
        scroll={{ x: 900 }}
        pagination={{ current: page, pageSize: 25, total: r.total, showSizeChanger: false, onChange: setPage, showTotal: (t) => count(t, "person", "people") }}
        expandable={{ expandedRowRender: (row) => <ScoreExplanation score={row.score} />, expandRowByClick: false }}
        columns={[
          { title: "#", width: 56, render: (_, __, i) => (page - 1) * 25 + i + 1 },
          {
            title: "Score",
            width: 80,
            render: (_, row) => (
              <Typography.Text strong style={{ color: scoreColor(row.score.score), fontSize: 16 }}>
                {row.score.score}
              </Typography.Text>
            ),
          },
          {
            title: "Person",
            render: (_, row) => (
              <Space direction="vertical" size={0}>
                <Link to={`/connections/${row.contact_id}`}>{row.full_name ?? "(no name)"}</Link>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  {[row.position, row.company_name].filter(Boolean).join(" · ") || "No position or company"}
                </Typography.Text>
              </Space>
            ),
          },
          { title: "Country", width: 130, render: (_, row) => <CountryCell row={row} /> },
          {
            title: "Confidence",
            width: 110,
            render: (_, row) => <Tag color={CONFIDENCE_COLOR[row.score.confidence]}>{row.score.confidence}</Tag>,
          },
          {
            title: "Why",
            render: (_, row) => (
              <Typography.Text style={{ fontSize: 13 }}>
                {row.score.positives
                  .filter((f) => f.dimension !== "evidence")
                  .sort((a, b) => b.points - a.points)
                  .slice(0, 2)
                  .map((f) => f.label)
                  .join("; ")}
              </Typography.Text>
            ),
          },
          { title: "Suggested next step", render: (_, row) => <Typography.Text style={{ fontSize: 13 }}>{row.score.recommended_action}</Typography.Text> },
          {
            title: <Tooltip title="Your judgment, used only to measure how good these suggestions are (Analytics)">Worth contacting?</Tooltip>,
            width: 120,
            render: (_, row) => {
              const set = (label: "relevant" | "not_relevant") => judge.mutate({ id: row.contact_id, label: row.feedback === label ? null : label });
              return (
                <Space size={4}>
                  <Button
                    size="small"
                    type={row.feedback === "relevant" ? "primary" : "text"}
                    icon={<LikeOutlined />}
                    aria-label="Worth contacting"
                    aria-pressed={row.feedback === "relevant"}
                    onClick={() => set("relevant")}
                  />
                  <Button
                    size="small"
                    type={row.feedback === "not_relevant" ? "primary" : "text"}
                    icon={<DislikeOutlined />}
                    aria-label="Not worth contacting"
                    aria-pressed={row.feedback === "not_relevant"}
                    onClick={() => set("not_relevant")}
                  />
                </Space>
              );
            },
          },
          {
            title: "",
            width: 150,
            render: (_, row) =>
              row.status === "do_not_contact" ? null : (
                <StartOutreachButton contactId={row.contact_id} name={row.full_name} objectiveKey={objective} size="small" type="link" />
              ),
          },
        ]}
      />
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        Model version {r.model_version} · last scored {new Date(r.last_run.finished_at).toLocaleString()}. Expand a row to see every factor.
        Scores rank people for this objective; they are not the chance of a reply, a job or a referral. ConnectIQ never contacts anyone.
      </Typography.Text>
    </Space>
  );
}

export function PrioritiesPage() {
  const today = localDate();
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [form] = Form.useForm<DayObjectiveInput>();
  const objectives = useQuery({ queryKey: ["priority-objectives"], queryFn: api.priorityObjectives, staleTime: 60_000 });
  const enrichment = useQuery({ queryKey: ["enrichment-options"], queryFn: api.enrichmentOptions, staleTime: Infinity });
  const industryOptions = (enrichment.data?.industries ?? []).map((i) => ({ value: i, label: i }));
  const countryOptions = (enrichment.data?.countries ?? []).map((c) => ({ value: c, label: c }));
  const day = useQuery({ queryKey: ["priority-day", today], queryFn: () => api.priorityDay(today) });
  const [lastRuns, setLastRuns] = useState<ScoreRun[] | null>(null);
  const [view, setView] = useState<"primary" | "secondary">("primary");

  const labels = useMemo(() => new Map((objectives.data ?? []).map((o) => [o.key, o.label])), [objectives.data]);
  const label = (key: string) => labels.get(key) ?? key;
  const saved = day.data?.objective ?? null;
  const starting = saved ?? day.data?.previous ?? null;

  const primary = Form.useWatch("primary_objective", form);
  // Fill the form when the saved objective changes, not on every refetch (that would undo your edits).
  const startingKey = starting ? `${starting.id}:${starting.updated_at}` : null;
  useEffect(() => {
    if (starting) form.setFieldsValue(toInput(starting));
  }, [startingKey, form]);

  const save = useMutation({
    mutationFn: async (values: DayObjectiveInput) => {
      await api.setPriorityDay(today, values);
      return api.runPriorities(today);
    },
    onSuccess: (runs) => {
      setLastRuns(runs);
      setView("primary");
      void queryClient.invalidateQueries({ queryKey: ["priority-day"] });
      void queryClient.invalidateQueries({ queryKey: ["priority-objectives"] });
      void queryClient.invalidateQueries({ queryKey: ["ranking"] });
      void queryClient.invalidateQueries({ queryKey: ["contact-scores"] });
    },
    onError: (e) => message.error(e instanceof ApiError ? e.message : "The objective couldn't be saved."),
  });
  const rerun = useMutation({
    mutationFn: () => api.runPriorities(today),
    onSuccess: (runs) => {
      setLastRuns(runs);
      void queryClient.invalidateQueries({ queryKey: ["ranking"] });
    },
    onError: (e) => message.error(e instanceof ApiError ? e.message : "Scoring failed."),
  });

  if (objectives.isPending || day.isPending) return <Skeleton active />;
  if (objectives.isError || day.isError) return <Alert type="error" showIcon message="Daily priorities couldn't be loaded." />;

  const catalog = objectives.data;
  const chosen = catalog.find((o) => o.key === (primary ?? starting?.primary_objective));
  const current = view === "secondary" && saved?.secondary_objective ? saved.secondary_objective : saved?.primary_objective;

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <PageHeader path="/priorities" />

      <Card
        title={
          <SectionTitle
            title={`Today's goal · ${new Date(`${today}T00:00:00`).toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}`}
            description="What you want from your network today. Saving ranks your connections for it."
          />
        }
        className="section"
      >
        {!saved && day.data?.previous && (
          <Alert
            style={{ marginBottom: 16 }}
            type="info"
            showIcon
            message={`Filled in from your objective on ${new Date(`${day.data.previous.for_date}T00:00:00`).toLocaleDateString()}. Change it or save it for today.`}
          />
        )}
        <Form<DayObjectiveInput>
          form={form}
          layout="vertical"
          initialValues={{ countries: [], industries: [], company_types: [], secondary_objective: null, work_arrangement: null, notes: null }}
          onFinish={(values) =>
            save.mutate({
              ...values,
              secondary_objective: values.secondary_objective ?? null,
              work_arrangement: values.work_arrangement ?? null,
              notes: values.notes?.trim() || null,
              countries: values.countries ?? [],
              industries: values.industries ?? [],
              company_types: values.company_types ?? [],
            })
          }
        >
          <Row gutter={16}>
            <Col xs={24} md={12}>
              <Form.Item name="primary_objective" label="Main objective" rules={[{ required: true, message: "Choose what you want to achieve." }]}>
                <Select placeholder="Choose an objective" options={catalog.map((o) => ({ value: o.key, label: o.label }))} />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item
                name="secondary_objective"
                label="Second objective (optional)"
                dependencies={["primary_objective"]}
                rules={[
                  ({ getFieldValue }) => ({
                    validator: (_, v) => (v && v === getFieldValue("primary_objective") ? Promise.reject(new Error("Pick a different one, or none.")) : Promise.resolve()),
                  }),
                ]}
              >
                <Select allowClear placeholder="None" options={catalog.map((o) => ({ value: o.key, label: o.label }))} />
              </Form.Item>
            </Col>
          </Row>
          {chosen && (
            <Typography.Paragraph type="secondary" style={{ marginTop: -12 }}>
              {chosen.description}
            </Typography.Paragraph>
          )}
          <Row gutter={16}>
            <Col xs={24} md={12}>
              <Form.Item
                name="countries"
                label="Target countries"
                tooltip="Where the people should be. Someone whose country is unknown is never ranked down for it; it shows as missing instead."
                extra={chosen?.default_countries.length ? `Leave empty to use ${chosen.default_countries.join(", ")}.` : undefined}
              >
                <Select mode="multiple" allowClear showSearch placeholder="Any country" options={countryOptions} optionFilterProp="label" />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item name="industries" label="Industries" tooltip="Matched against a company's industry when it's known (Companies page: company research).">
                <Select mode="tags" placeholder="Any industry" tokenSeparators={[","]} options={industryOptions} />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item name="company_types" label="Company types" tooltip="Matched against a company's size when it's known.">
                <Select mode="multiple" allowClear placeholder="Any" options={COMPANY_TYPES} />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item name="work_arrangement" label="Work arrangement">
                <Select allowClear placeholder="Any" options={WORK} />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="notes" label="Notes for yourself">
            <Input.TextArea rows={2} maxLength={2000} placeholder="For example: focus on fintech this week" />
          </Form.Item>
          <Space wrap>
            <Button type="primary" htmlType="submit" icon={<ThunderboltOutlined />} loading={save.isPending}>
              {saved ? "Save and rank again" : "Save and rank my contacts"}
            </Button>
            {saved && (
              <Button icon={<ReloadOutlined />} loading={rerun.isPending} onClick={() => rerun.mutate()}>
                Rescore with new data
              </Button>
            )}
          </Space>
        </Form>
        {lastRuns && (
          <Alert style={{ marginTop: 16 }} type="success" showIcon message="Ranked" description={`${runSummary(lastRuns, label)}. Unchanged people keep their score.`} />
        )}
      </Card>

      {saved && current && (
        <Card
          className="section"
          title={
            <SectionTitle
              title={`Who to contact for: ${label(current)}`}
              description="Your connections ranked for this goal, each with the reasons. Mark suggestions as worth it or not to see how good the ranking is in Analytics."
            />
          }
        >
          {saved.secondary_objective && (
            <Segmented
              style={{ marginBottom: 16, maxWidth: "100%", overflowX: "auto" }}
              value={view}
              onChange={(v) => setView(v as "primary" | "secondary")}
              options={[
                { value: "primary", label: label(saved.primary_objective) },
                { value: "secondary", label: label(saved.secondary_objective) },
              ]}
            />
          )}
          <RankingTable
            key={current}
            objective={current}
            label={label(current)}
            targets={saved.countries.length ? saved.countries : (objectives.data?.find((o) => o.key === current)?.default_countries ?? [])}
          />
        </Card>
      )}
    </Space>
  );
}
