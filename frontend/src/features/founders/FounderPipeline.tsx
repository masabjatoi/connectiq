import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Select, Skeleton } from "antd";
import { Link } from "react-router-dom";

import { api } from "../../api/client";
import { localDate, showDate } from "../../lib/dates";
import { directoryLink } from "./filters";
import { ReachTag, choices, errorText, useFounderOptions } from "./shared";
import type { Option } from "./types";

const PER_STAGE = 8;

function Stage({ stage, total, stages }: { stage: Option; total: number; stages: Option[] }) {
  const client = useQueryClient();
  const { message } = AntApp.useApp();
  const query = { stage: stage.key, page: 1, page_size: PER_STAGE };
  const list = useQuery({ queryKey: ["founders", "list", query], queryFn: () => api.founders(query), enabled: total > 0 });
  const move = useMutation({
    mutationFn: ({ id, to }: { id: string; to: string }) => api.updateFounder(id, { stage: to }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["founders"] }),
    onError: (e) => message.error(errorText(e)),
  });
  return (
    <section className="founder-stage" aria-label={stage.label}>
      <header>
        <span>{stage.label}</span>
        <span className="founder-quiet">{total.toLocaleString()}</span>
      </header>
      {total > 0 && !list.data && <Skeleton active paragraph={{ rows: 2 }} title={false} />}
      {total === 0 && <p className="founder-quiet">Nobody here.</p>}
      {list.data?.items.map((f) => (
        <article key={f.id} className="founder-card">
          <Link to={`/founders/${f.id}`} className="founder-name">
            {f.name}
          </Link>
          <span className="founder-quiet">{f.company_name}</span>
          {f.best_idea && <span className="founder-card-idea">{f.best_idea}</span>}
          {f.next_action_on && (
            <span className="founder-quiet">
              {showDate(f.next_action_on)}: {f.next_action ?? "next step"}
            </span>
          )}
          <span>
            <ReachTag founder={f} />
          </span>
          <Select
            size="small"
            value={f.stage}
            aria-label={`Move ${f.name} to another stage`}
            loading={move.isPending && move.variables?.id === f.id}
            onChange={(to: string) => move.mutate({ id: f.id, to })}
            options={choices(stages)}
          />
        </article>
      ))}
      {total > PER_STAGE && (
        <Link to={directoryLink({ stage: stage.key })}>
          <Button type="link" size="small">
            See all {total.toLocaleString()}
          </Button>
        </Link>
      )}
    </section>
  );
}

export function FounderPipeline() {
  const today = localDate();
  const summary = useQuery({ queryKey: ["founders", "summary", today], queryFn: () => api.founderSummary(today) });
  const options = useFounderOptions();
  const stages = options.data?.pipeline ?? [];
  if (summary.isError) return <Alert type="error" showIcon message="The pipeline couldn't be loaded." />;
  if (!summary.data || !stages.length) return <Skeleton active />;
  return (
    <div className="founder-board">
      {stages.map((s) => (
        <Stage key={s.key} stage={s} total={summary.data.by_stage[s.key] ?? 0} stages={stages} />
      ))}
    </div>
  );
}
