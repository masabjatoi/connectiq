import { useQuery } from "@tanstack/react-query";
import { Alert, Collapse, Drawer, Space, Spin, Tag, Typography } from "antd";

import { ApiError, api } from "../../api/client";
import type { ResearchReply } from "../../api/types";

export interface ResearchTarget {
  id: string;
  name: string | null;
}

/**
 * Web research on one person, opened from a chat card or a row of the Connections table.
 * Results are cached for the session, so reopening the same person doesn't spend another search.
 */
export function ResearchDrawer({ jobId, target, onClose }: { jobId: string; target: ResearchTarget | null; onClose: () => void }) {
  const result = useQuery({
    queryKey: ["research", jobId, target?.id],
    queryFn: () => api.research(jobId, target!.id),
    enabled: target !== null,
    staleTime: Infinity,
    gcTime: 60 * 60 * 1000,
    retry: false,
  });
  return (
    <Drawer open={target !== null} width={600} title={target ? `Research: ${target.name ?? "this person"}` : ""} onClose={onClose}>
      {result.isFetching && (
        <Space>
          <Spin size="small" /> <Typography.Text type="secondary">Searching the web and checking each result...</Typography.Text>
        </Space>
      )}
      {result.isError && (
        <Alert type="error" showIcon message={result.error instanceof ApiError ? result.error.message : "Something went wrong."} />
      )}
      {result.data && !result.isFetching && <ResearchView result={result.data} />}
    </Drawer>
  );
}

function SourceList({ title, sources }: { title: string; sources: ResearchReply["sources"] }) {
  if (sources.length === 0) return null;
  return (
    <div>
      <Typography.Text strong>{title}</Typography.Text>
      <ul style={{ paddingLeft: 0, listStyle: "none", marginTop: 4 }}>
        {sources.map((s) => (
          <li key={s.number} style={{ marginBottom: 4 }}>
            <Typography.Text type="secondary">[{s.number}] </Typography.Text>
            <a href={s.url} target="_blank" rel="noopener noreferrer">
              {s.title || s.url}
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Unconfirmed({ links, label }: { links: ResearchReply["possible"]; label: string }) {
  if (links.length === 0) return null;
  return (
    <Collapse
      size="small"
      items={[
        {
          key: "possible",
          label: (
            <Space size={6}>
              <Tag color="orange">{links.length}</Tag>
              {label}
            </Space>
          ),
          children: (
            <ul style={{ paddingLeft: 18, margin: 0 }}>
              {links.map((p) => (
                <li key={p.url}>
                  <a href={p.url} target="_blank" rel="noopener noreferrer">
                    {p.title || p.url}
                  </a>
                </li>
              ))}
            </ul>
          ),
        },
      ]}
    />
  );
}

function ResearchView({ result }: { result: ResearchReply }) {
  const person = result.sources.filter((s) => s.about === "person");
  const company = result.sources.filter((s) => s.about === "company");
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <div>
        <Typography.Text strong>{result.person.name}</Typography.Text>
        <div>
          <Typography.Text type="secondary">
            {[result.person.position, result.person.company].filter(Boolean).join(" at ") || "No position in your file"}
          </Typography.Text>
        </div>
      </div>
      {/* Plain text only: the model's words are never rendered as HTML. */}
      <div style={{ whiteSpace: "pre-wrap", lineHeight: 1.6 }}>{result.summary}</div>
      <SourceList title="About this person" sources={person} />
      <SourceList title="About the company" sources={company} />
      {result.sources.length > 0 && (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          Only pages that name this person together with their company (or their own profile), and company pages linked to them,
          are used for the summary. Check the sources before relying on it.
        </Typography.Text>
      )}
      <Unconfirmed
        links={result.possible.filter((p) => p.about === "person")}
        label="Same name, company not mentioned: may be someone else"
      />
      <Unconfirmed
        links={result.possible.filter((p) => p.about === "company")}
        label="A company with the same name, not linked to this person: may be a different company"
      />
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        Searched for: {result.queries.join("  |  ")}. Sent to the web search: this person's name, company and title.
      </Typography.Text>
    </Space>
  );
}
