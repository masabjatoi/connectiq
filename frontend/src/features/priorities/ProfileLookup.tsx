import { SearchOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Checkbox, InputNumber, Popconfirm, Progress, Space, Typography } from "antd";
import { useEffect, useState } from "react";

import { ApiError, api } from "../../api/client";
import type { EnrichmentRun } from "../../api/types";
import { useDebounced } from "../../lib/useDebounced";

const ACTIVE = new Set(["queued", "processing"]);
const NOTE = "Only the profile links are sent to Bright Data, which reads the public page logged out. Locations are saved as unverified, with the profile as the source; your own values always win.";

function plural(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString()} ${n === 1 ? one : many}`;
}

/** The latest lookup, polled while it runs; refreshes rankings and contacts when it finishes. */
function useLookupStatus() {
  const qc = useQueryClient();
  const status = useQuery({
    queryKey: ["enrichment-status"],
    queryFn: api.enrichmentStatus,
    refetchInterval: (q) => (q.state.data?.latest_profile_run && ACTIVE.has(q.state.data.latest_profile_run.status) ? 4000 : false),
  });
  const run = status.data?.latest_profile_run ?? null;
  const running = !!run && ACTIVE.has(run.status);
  const [wasRunning, setWasRunning] = useState(false);
  useEffect(() => {
    if (wasRunning && !running) {
      void qc.invalidateQueries({ queryKey: ["ranking"] });
      void qc.invalidateQueries({ queryKey: ["contacts"] });
      void qc.invalidateQueries({ queryKey: ["contact"] });
      void qc.invalidateQueries({ queryKey: ["profile-estimate"] });
    }
    setWasRunning(running);
  }, [running, wasRunning, qc]);
  return { status, run, running, ready: status.data?.coverage.profiles_ready ?? false };
}

function RunProgress({ run }: { run: EnrichmentRun }) {
  const qc = useQueryClient();
  const stop = useMutation({
    mutationFn: () => api.stopResearch(run.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["enrichment-status"] }),
  });
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <Progress percent={run.total ? Math.round((100 * run.processed) / run.total) : 0} size="small" />
      <Space wrap>
        <Typography.Text type="secondary">
          Looking up {plural(run.total, "profile")}: {run.processed} done, {run.updated} with a location. Bright Data takes a minute or two per batch.
        </Typography.Text>
        <Button size="small" danger loading={stop.isPending} onClick={() => stop.mutate()}>
          Stop
        </Button>
      </Space>
    </Space>
  );
}

function LastRun({ run }: { run: EnrichmentRun }) {
  const failed = Number(run.summary.failed ?? 0);
  return (
    <Typography.Text type={run.status === "completed" ? "secondary" : "warning"}>
      Last lookup: {run.status === "completed" ? "finished" : run.status}, {run.processed} of {plural(run.total, "profile")}, {run.updated} with a
      location{failed ? `, ${failed} Bright Data couldn't read` : ""}.{run.error_message ? ` ${run.error_message}` : ""}
    </Typography.Text>
  );
}

type Scope = { objective: string } | { everyone: true };

/** Choose how many people to look up, see the cost, start, and follow the progress. */
export function ProfileLookupForm({ scope, first = 25 }: { scope: Scope; first?: number }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const { run, running, ready, status } = useLookupStatus();
  const [limit, setLimit] = useState(first);
  const [redo, setRedo] = useState(false);
  const debouncedLimit = useDebounced(limit, 300);
  const q = { ...scope, limit: debouncedLimit, redo };
  const est = useQuery({ queryKey: ["profile-estimate", q], queryFn: () => api.profileEstimate(q), enabled: ready });
  const start = useMutation({
    mutationFn: () => api.startProfileLookup({ ...scope, limit, redo }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["enrichment-status"] }),
    onError: (e) => message.error(e instanceof ApiError ? e.message : "The lookup couldn't start."),
  });
  if (status.isPending) return null;
  if (!ready)
    return (
      <Alert
        type="info"
        showIcon
        message="Looking up public profiles isn't set up on this ConnectIQ yet"
        description="It needs a Bright Data API key: add it as BRIGHTDATA_API_KEY in the server's .env and restart. Then you can start it here."
      />
    );
  const e = est.data;
  const cost = e?.cost != null ? ` About $${e.cost.toFixed(2)}.` : "";
  const everyone = "everyone" in scope;
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <Typography.Text type="secondary">{NOTE}</Typography.Text>
      {running && run ? (
        <RunProgress run={run} />
      ) : (
        <>
          <Space wrap align="center">
            <span>{everyone ? "Your" : "The top"}</span>
            <InputNumber min={1} max={1000} value={limit} onChange={(v) => setLimit(v ?? 1)} />
            <span>{everyone ? "newest connections" : "people in this ranking"}</span>
            {!everyone && (
              <Checkbox checked={redo} onChange={(ev) => setRedo(ev.target.checked)}>
                Include people looked up before
              </Checkbox>
            )}
          </Space>
          <Space wrap align="center">
            <Typography.Text>
              {e ? (e.profiles ? `${plural(e.profiles, "profile")} to look up.${cost}` : "Everyone here was looked up already or has a country you confirmed.") : " "}
            </Typography.Text>
            <Popconfirm
              title={`Send ${plural(e?.profiles ?? 0, "profile link")} to Bright Data?`}
              description={e?.cost != null ? `About $${e.cost.toFixed(2)}, charged by Bright Data.` : "Bright Data charges per profile it reads."}
              okText="Look up"
              onConfirm={() => start.mutate()}
              disabled={!e?.profiles}
            >
              <Button type="primary" disabled={!e?.profiles} loading={start.isPending}>
                Look up profiles
              </Button>
            </Popconfirm>
          </Space>
          {run && <LastRun run={run} />}
        </>
      )}
    </Space>
  );
}

/** On Daily Priorities: look up the top of this objective's ranking. */
export function RankingProfileLookup({ objective }: { objective: string }) {
  const { ready, status } = useLookupStatus();
  if (status.isPending) return null;
  if (!ready) return <ProfileLookupForm scope={{ objective }} />; // says what's missing
  return (
    <Alert
      type="info"
      showIcon
      icon={<SearchOutlined />}
      message="Where are these people? Look up their public LinkedIn profiles"
      description={<ProfileLookupForm scope={{ objective }} />}
    />
  );
}

/** On a contact's page: look up this one person. */
export function ContactProfileLookup({ contactId, hasProfile }: { contactId: string; hasProfile: boolean }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const { run, running, ready } = useLookupStatus();
  const mine = !!run && run.total === 1 && running;
  const start = useMutation({
    mutationFn: () => api.startProfileLookup({ contact_ids: [contactId], limit: 1, redo: true }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["enrichment-status"] });
      message.info("Looking up the public profile. This takes a minute or two.");
    },
    onError: (e) => message.error(e instanceof ApiError ? e.message : "The lookup couldn't start."),
  });
  if (!ready || !hasProfile) return null;
  return (
    <Popconfirm
      title="Look up this public profile?"
      description="The profile link is sent to Bright Data, which charges per profile."
      okText="Look up"
      onConfirm={() => start.mutate()}
      disabled={running}
    >
      <Button size="small" icon={<SearchOutlined />} loading={start.isPending || mine} disabled={running && !mine}>
        {mine ? "Looking up" : "Look up location"}
      </Button>
    </Popconfirm>
  );
}
