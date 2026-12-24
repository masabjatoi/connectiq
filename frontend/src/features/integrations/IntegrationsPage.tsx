import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Empty, Pagination, Skeleton } from "antd";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { api } from "../../api/client";
import { PageHeader, Section } from "../../components/PageHeader";
import { ExtensionCard, PairingCard } from "./ExtensionCard";
import { LinkedInCard } from "./LinkedInCard";
import { PublicationRow } from "./PublicationRow";
import { connectProblem } from "./publication";

const PAGE_SIZE = 10;

function Publications() {
  const [page, setPage] = useState(1);
  const list = useQuery({ queryKey: ["publications", "all", page], queryFn: () => api.publications(page, PAGE_SIZE) });
  return (
    <Section title="Publishing queue and history" description="Every post sent to LinkedIn or waiting to go, newest first.">
      {list.isPending ? (
        <Skeleton active />
      ) : list.isError ? (
        <Alert type="error" showIcon message="The queue couldn't be loaded." />
      ) : list.data.total === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Nothing yet. Approve a post in Content, then choose Publish." />
      ) : (
        <>
          {list.data.items.map((p) => (
            <PublicationRow key={p.id} publication={p} title={<Link to={`/content?open=${p.post_id}`}>{p.post_title ?? "Post"}</Link>} />
          ))}
          {list.data.total > PAGE_SIZE && <Pagination size="small" current={page} pageSize={PAGE_SIZE} total={list.data.total} onChange={setPage} showSizeChanger={false} />}
        </>
      )}
    </Section>
  );
}

export function IntegrationsPage() {
  const [params, setParams] = useSearchParams();
  const pair = params.get("pair");
  // LinkedIn sends you back with the result in the address; show it once and clean the address.
  const [result, setResult] = useState<{ ok: boolean; reason: string | null } | null>(null);
  const returned = params.get("linkedin");
  useEffect(() => {
    if (!returned) return;
    setResult({ ok: returned === "connected", reason: params.get("reason") });
    setParams({}, { replace: true });
  }, [returned, params, setParams]);
  const health = useQuery({ queryKey: ["linkedin"], queryFn: api.linkedin });

  return (
    <div className="page-stack">
      <PageHeader path="/integrations" />
      {result && (
        <Alert
          type={result.ok ? "success" : "error"}
          showIcon
          closable
          onClose={() => setResult(null)}
          message={result.ok ? "LinkedIn is connected" : "LinkedIn wasn't connected"}
          description={result.ok ? undefined : connectProblem(result.reason)}
        />
      )}
      {pair && <PairingCard pairingId={pair} onDone={() => setParams({}, { replace: true })} />}
      {health.isPending ? (
        <Skeleton active />
      ) : health.isError ? (
        <Alert type="error" showIcon message="LinkedIn's status couldn't be loaded." action={<Button onClick={() => void health.refetch()}>Try again</Button>} />
      ) : (
        <LinkedInCard health={health.data} />
      )}
      <Publications />
      <ExtensionCard />
    </div>
  );
}
