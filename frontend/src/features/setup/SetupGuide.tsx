import { CheckOutlined, ExportOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Progress, Skeleton, Space, Typography } from "antd";
import { useState } from "react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api } from "../../api/client";
import { PageHeader, Section } from "../../components/PageHeader";
import { localDate } from "../../lib/dates";
import { count } from "../../lib/plural";
import { ArchiveImportPanel } from "../archive/ArchiveImportPanel";
import { useMe } from "../auth/useMe";
import { ProfileLookupForm } from "../priorities/ProfileLookup";
import { doneSteps, isLocked, nextStep, STEP_KEYS, type StepKey } from "./progress";

const LINKEDIN_EXPORT = "https://www.linkedin.com/mypreferences/d/download-my-data";
const ACTIVE = new Set(["queued", "processing"]);
const COMPANIES = { limit: 100, min_people: 1, use_web: false, redo: false };

const TITLES: Record<StepKey, { title: string; optional?: boolean }> = {
  request: { title: "Ask LinkedIn for your data" },
  upload: { title: "Upload the file" },
  places: { title: "Find where people live", optional: true },
  companies: { title: "Learn about their companies", optional: true },
  goal: { title: "Choose what you want from your network", optional: true },
};

function RequestStep({ onNext }: { onNext: () => void }) {
  return (
    <>
      <Typography.Paragraph>LinkedIn gives everyone a copy of their own data. On the page below:</Typography.Paragraph>
      <ol className="setup-list">
        <li>Choose the larger archive, with connections and messages in it.</li>
        <li>Press Request archive.</li>
        <li>Wait for LinkedIn's email with the download link. It can take a day.</li>
      </ol>
      <Space wrap>
        <Button type="primary" icon={<ExportOutlined />} href={LINKEDIN_EXPORT} target="_blank" rel="noopener noreferrer">
          Open LinkedIn's data page
        </Button>
        <Button onClick={onNext}>I have the file</Button>
      </Space>
    </>
  );
}

function UploadStep() {
  const imports = useQuery({ queryKey: ["archive-imports"], queryFn: api.archiveImports });
  const importing = imports.data?.some((i) => i.status === "applied" && i.result.connections?.status === "processing");
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      {importing && <Alert type="info" showIcon message="Your connections are being imported" description="This takes a minute or so. The guide moves on by itself." />}
      <ArchiveImportPanel compact />
      <Typography.Text type="secondary">
        Only have Connections.csv? <Link to="/settings?tab=imports&import=csv">Upload it here</Link> instead, then come back.
      </Typography.Text>
    </Space>
  );
}

function PlacesStep({ people, known }: { people: number; known: number }) {
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Typography.Text>
        LinkedIn's file doesn't say where anyone lives. ConnectIQ can read it from their public profiles, so you can filter by country and city. {known.toLocaleString()} of your{" "}
        {count(people, "person", "people")} {known === 1 ? "has" : "have"} a country so far.
      </Typography.Text>
      <ProfileLookupForm scope={{ everyone: true }} first={100} />
    </Space>
  );
}

function CompaniesStep() {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const status = useQuery({
    queryKey: ["enrichment-status"],
    queryFn: api.enrichmentStatus,
    refetchInterval: (q) => (q.state.data?.latest_run && ACTIVE.has(q.state.data.latest_run.status) ? 3000 : false),
  });
  const estimate = useQuery({ queryKey: ["enrichment-estimate", COMPANIES], queryFn: () => api.researchEstimate(COMPANIES) });
  const start = useMutation({
    mutationFn: () => api.startResearch(COMPANIES),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["enrichment-status"] }),
    onError: (e) => message.error(e.message),
  });
  if (status.isPending || estimate.isPending) return <Skeleton active paragraph={{ rows: 2 }} />;
  const run = status.data?.latest_run;
  const e = estimate.data;
  if (!status.data?.coverage.ai_ready)
    return (
      <Alert
        type="info"
        showIcon
        message="Not available on this ConnectIQ yet"
        description="It needs an AI provider, which the person who runs this ConnectIQ sets up (ASSIST_PROVIDER). You can do this step later from Companies."
      />
    );
  if (run && ACTIVE.has(run.status))
    return (
      <Space direction="vertical" style={{ width: "100%" }}>
        <Progress percent={run.total ? Math.round((100 * run.processed) / run.total) : 0} size="small" />
        <Typography.Text type="secondary">
          {run.processed} of {count(run.total, "company", "companies")} done. It keeps going if you leave this page.
        </Typography.Text>
      </Space>
    );
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Typography.Text>
        Finds the industry, headquarters and size of the companies most of your connections work at. Only company names are sent to the AI, never people. The answers are marked as
        guesses until you confirm them.
      </Typography.Text>
      {e?.companies ? (
        <Space wrap>
          <Button type="primary" loading={start.isPending} onClick={() => start.mutate()}>
            Research {count(e.companies, "company", "companies")}
          </Button>
          <Typography.Text type="secondary">About {count(e.model_calls, "AI call")}.</Typography.Text>
        </Space>
      ) : (
        <Typography.Text type="secondary">There are no companies left to research.</Typography.Text>
      )}
    </Space>
  );
}

function GoalStep() {
  return (
    <Space direction="vertical" size="middle">
      <Typography.Text>Pick a goal, such as finding clients or a job, and ConnectIQ ranks your connections for it and shows why. You can change it every day.</Typography.Text>
      <Link to="/priorities">
        <Button type="primary">Choose a goal in Priorities</Button>
      </Link>
    </Space>
  );
}

/** From an empty account to a useful one: get the file, upload it, fill in what LinkedIn leaves out, choose a goal. */
export function SetupGuide({ people }: { people: number }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const today = localDate();
  const status = useQuery({ queryKey: ["enrichment-status"], queryFn: api.enrichmentStatus });
  const day = useQuery({ queryKey: ["priority-day", today], queryFn: () => api.priorityDay(today) });
  const [passed, setPassed] = useState<Set<StepKey>>(new Set());
  const [chosen, setChosen] = useState<StepKey | null>(null);

  const coverage = status.data?.coverage;
  const done = doneSteps({ people, coverage, hasGoal: !!day.data?.objective });
  const open = chosen ?? nextStep(done, passed, people);
  const pass = (step: StepKey) => {
    setPassed((p) => new Set(p).add(step));
    setChosen(null);
  };
  const finish = useMutation({
    mutationFn: () => api.setSetupFinished(true),
    onSuccess: (me) => {
      queryClient.setQueryData(["me"], me);
      message.success("You can open the setup guide again from the account menu.");
      navigate("/");
    },
    onError: (e) => message.error(e.message),
  });

  const content: Record<StepKey, ReactNode> = {
    request: <RequestStep onNext={() => pass("request")} />,
    upload: <UploadStep />,
    places: <PlacesStep people={people} known={coverage?.contacts_with_country ?? 0} />,
    companies: <CompaniesStep />,
    goal: <GoalStep />,
  };

  return (
    <Section
      title="Set up ConnectIQ"
      description="A few steps from an empty account to one that knows your network. Only the first two are needed."
      extra={
        <Typography.Text type="secondary">
          {done.size} of {STEP_KEYS.length} done
        </Typography.Text>
      }
    >
      <ol className="setup-steps">
        {STEP_KEYS.map((key, i) => {
          const { title, optional } = TITLES[key];
          const isOpen = key === open;
          const isDone = done.has(key);
          return (
            <li key={key} className={`setup-step${isOpen ? " is-open" : ""}${isDone ? " is-done" : ""}`}>
              <button type="button" className="setup-step-head" disabled={isLocked(key, people)} aria-expanded={isOpen} onClick={() => setChosen(key)}>
                <span className="setup-step-number" aria-hidden>
                  {isDone ? <CheckOutlined /> : i + 1}
                </span>
                <span className="setup-step-title">{title}</span>
                {(isDone || optional) && <span className="setup-step-note">{isDone ? "Done" : "Optional"}</span>}
              </button>
              {isOpen && (
                <div className="setup-step-body">
                  {content[key]}
                  {optional && !isDone && (
                    <Button type="link" className="setup-later" onClick={() => pass(key)}>
                      Do this later
                    </Button>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ol>
      <div className="setup-end">
        {people > 0 ? (
          <Button type={open ? "default" : "primary"} loading={finish.isPending} onClick={() => finish.mutate()}>
            Finish setup
          </Button>
        ) : (
          <Button type="text" loading={finish.isPending} onClick={() => finish.mutate()}>
            Skip setup
          </Button>
        )}
      </div>
    </Section>
  );
}

/** The guide on its own page, reached from the account menu or the reminder on Today. */
export function SetupPage() {
  const board = useQuery({ queryKey: ["dashboard"], queryFn: api.dashboard });
  return (
    <div className="page-stack">
      <PageHeader path="/setup" />
      {board.isPending ? (
        <Skeleton active />
      ) : board.isError ? (
        <Alert type="error" showIcon message="The setup guide couldn't be loaded." description={board.error.message} />
      ) : (
        <SetupGuide people={board.data.network.contacts} />
      )}
    </div>
  );
}

/** On Today, once people are in: what's left, until the setup is finished. */
export function SetupReminder() {
  const me = useMe();
  if (!me.data || me.data.setup_finished) return null;
  return (
    <Alert
      type="info"
      showIcon
      message="Your people are in"
      description="Next, find where they live, learn about their companies and choose a goal."
      action={
        <Link to="/setup">
          <Button size="small" type="primary">
            Continue setup
          </Button>
        </Link>
      }
    />
  );
}
