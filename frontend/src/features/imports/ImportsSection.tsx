import { useQuery } from "@tanstack/react-query";
import { Badge, Table, Tabs, Tag, Typography } from "antd";
import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";

import { api } from "../../api/client";
import { Section } from "../../components/PageHeader";
import type { ImportBatch } from "../../api/types";
import { ArchiveImportPanel } from "../archive/ArchiveImportPanel";
import { ReviewQueue } from "../archive/ReviewQueue";
import { WorkspacePage } from "../workspace/WorkspacePage";
import { showDateTime } from "../../lib/dates";

const KIND_LABEL: Record<string, string> = {
  connections: "Connections CSV",
  messages: "Archive: messages",
  invitations: "Archive: invitations",
};

function ImportHistory() {
  const batches = useQuery({ queryKey: ["import-batches"], queryFn: api.importBatches });
  return (
    <>
      <Typography.Paragraph type="secondary">
        Every import, newest first. Deleting a connections file removes its rows but never the people in it or what you entered about them; the import stays here, marked removed.
      </Typography.Paragraph>
      <Table<ImportBatch>
        rowKey="id"
        size="small"
        loading={batches.isFetching}
        dataSource={batches.data}
        pagination={false}
        scroll={{ x: 800 }}
        locale={{ emptyText: "No imports yet." }}
        columns={[
          { title: "What", render: (_, b) => KIND_LABEL[b.kind] ?? b.kind },
          { title: "File", render: (_, b) => b.source_filename ?? "" },
          { title: "Uploaded", render: (_, b) => (b.uploaded_at ? showDateTime(b.uploaded_at) : "") },
          { title: "Rows", dataIndex: "rows", align: "right" },
          { title: "New people", dataIndex: "contacts_new", align: "right" },
          { title: "Linked", dataIndex: "contacts_existing", align: "right" },
          { title: "Not linked", dataIndex: "rows_unlinked", align: "right" },
          {
            title: "Changes",
            render: (_, b) =>
              Object.entries(b.changes)
                .filter(([, n]) => n > 0)
                .map(([k, n]) => <Tag key={k}>{`${n} ${k.replace(/_/g, " ")}`}</Tag>),
          },
          { title: "Status", render: (_, b) => <Tag color={b.status === "applied" ? "green" : "default"}>{b.status}</Tag> },
        ]}
      />
    </>
  );
}

export const IMPORT_TABS = ["archive", "csv", "review", "history"] as const;
export type ImportTab = (typeof IMPORT_TABS)[number];

/** Everything about getting data in: the LinkedIn archive, a connections CSV (with its analysis), the review queue and the import history. */
export function ImportsSection() {
  const [params, setParams] = useSearchParams();
  const raw = params.get("import");
  const tab: ImportTab = IMPORT_TABS.includes(raw as ImportTab) ? (raw as ImportTab) : "archive";
  const reviews = useQuery({ queryKey: ["match-reviews", "open", 1], queryFn: () => api.matchReviews("open", 1) });
  const open = reviews.data?.total ?? 0;
  // A link elsewhere on the page (for example "waiting for review") opens a tab here: bring the section into view.
  useEffect(() => {
    if (raw) document.getElementById("import")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [raw]);
  return (
    <Section
      id="import"
      title="Import data"
      description="Bring in what LinkedIn exports for you: the full archive (connections, messages, invitations, applications, saved posts) or just the connections CSV."
    >
      <Tabs
        activeKey={tab}
        destroyInactiveTabPane={false}
        onChange={(key) => {
          const next = new URLSearchParams(params);
          next.set("import", key);
          setParams(next, { replace: true });
        }}
        items={[
          { key: "archive", label: "LinkedIn archive (.zip)", children: <ArchiveImportPanel /> },
          { key: "csv", label: "Connections CSV", children: <WorkspacePage /> },
          {
            key: "review",
            label: (
              <Badge count={open} size="small" offset={[8, -2]}>
                Review matches
              </Badge>
            ),
            children: <ReviewQueue />,
          },
          { key: "history", label: "Import history", children: <ImportHistory /> },
        ]}
      />
    </Section>
  );
}
