import { useQuery } from "@tanstack/react-query";
import { Card, Space, Table, Tabs, Tag, Typography } from "antd";

import { api } from "../../api/client";
import type { ImportBatch } from "../../api/types";
import { WorkspacePage } from "../workspace/WorkspacePage";

function ImportHistory() {
  const batches = useQuery({ queryKey: ["import-batches"], queryFn: api.importBatches });
  return (
    <Card size="small">
      <Typography.Paragraph type="secondary">
        Every file you imported, newest first. Deleting a file removes its rows but never the people in it or what you entered about them; the file stays here, marked removed.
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
          { title: "File", render: (_, b) => b.source_filename ?? "Connections file" },
          { title: "Uploaded", render: (_, b) => (b.uploaded_at ? new Date(b.uploaded_at).toLocaleString() : "") },
          { title: "Rows", dataIndex: "rows", align: "right" },
          { title: "New people", dataIndex: "contacts_new", align: "right" },
          { title: "Already known", dataIndex: "contacts_existing", align: "right" },
          { title: "No profile URL", dataIndex: "rows_unlinked", align: "right" },
          {
            title: "Changed vs. before",
            render: (_, b) =>
              Object.entries(b.changes)
                .filter(([, n]) => n > 0)
                .map(([k, n]) => <Tag key={k}>{`${n} ${k}`}</Tag>),
          },
          { title: "Status", render: (_, b) => <Tag color={b.status === "applied" ? "green" : "default"}>{b.status}</Tag> },
        ]}
      />
    </Card>
  );
}

/** Imports and analysis (the Phase 1-5 workspace, unchanged), import history, and later the app's settings. */
export function SettingsPage() {
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Typography.Title level={3} style={{ margin: 0 }}>
        Settings
      </Typography.Title>
      <Tabs
        destroyInactiveTabPane={false}
        items={[
          { key: "imports", label: "Imports & analysis", children: <WorkspacePage /> },
          { key: "history", label: "Import history", children: <ImportHistory /> },
        ]}
      />
    </Space>
  );
}
