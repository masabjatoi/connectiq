import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Card, Skeleton, Space } from "antd";
import { Link } from "react-router-dom";

import { api } from "../../api/client";
import { ApproachPanel } from "./ApproachPanel";
import { IdeasPanel } from "./IdeasPanel";
import { ResearchPanel } from "./ResearchPanel";
import { StatusTag, TierTag, errorText, useFounder, useFounderOptions } from "./shared";

/** The Research tab on a person's page: the same record, for anyone you reach out to, founder or not. */
export function ContactResearch({ contactId }: { contactId: string }) {
  const client = useQueryClient();
  const { message } = AntApp.useApp();
  const options = useFounderOptions();
  const query = { contact_id: contactId, include_off_limits: true };
  const found = useQuery({ queryKey: ["founders", "list", query], queryFn: () => api.founders(query) });
  const id = found.data?.items[0]?.id ?? "";
  const founder = useFounder(id);
  const add = useMutation({
    mutationFn: () => api.addFounder({ contact_id: contactId }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["founders"] }),
    onError: (e) => message.error(errorText(e)),
  });
  if (found.isError || founder.isError) return <Alert type="error" showIcon message="Research couldn't be loaded." />;
  if (found.isPending || (id && founder.isPending)) return <Skeleton active />;
  if (!founder.data)
    return (
      <Card>
        <Space direction="vertical">
          <span>Keep what you learn about this person here: who they are, what their company does, and why you'd write to them.</span>
          <Button type="primary" loading={add.isPending} onClick={() => add.mutate()}>
            Start research
          </Button>
        </Space>
      </Card>
    );
  const f = founder.data;
  const o = options.data;
  return (
    <div className="page-stack">
      <Space wrap>
        <StatusTag founder={f} />
        <TierTag founder={f} options={o?.tiers} />
        <Link to={`/founders/${f.id}`}>Open the full research page</Link>
      </Space>
      <ApproachPanel f={f} o={o} />
      <IdeasPanel f={f} o={o} />
      <ResearchPanel f={f} o={o} />
    </div>
  );
}
