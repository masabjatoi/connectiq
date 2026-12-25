import { InboxOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Card, Checkbox, Descriptions, Popconfirm, Space, Table, Tag, Typography, Upload } from "antd";
import { useState } from "react";

import { ApiError, api } from "../../api/client";
import type { ArchiveImport } from "../../api/types";
import { SectionTitle } from "../../components/PageHeader";
import { showDate, showDateTime } from "../../lib/dates";

const day = (iso: string | null | undefined) => (iso ? showDate(iso) : "");
const n = (v: number | undefined) => (v ?? 0).toLocaleString();

/** What applying would do, counted from the archive and your contacts. Nothing has been written yet. */
export function ArchivePreviewCard({ imp }: { imp: ArchiveImport }) {
  const { messages: m, invitations: inv, connections: c, later } = imp.preview;
  return (
    <Space direction="vertical" size="small" style={{ width: "100%" }}>
      {m && (
        <Descriptions size="small" column={{ xs: 1, sm: 1, md: 2, lg: 2, xl: 2, xxl: 2 }} bordered title="Messages">
          <Descriptions.Item label="Messages">
            {n(m.messages)} in {n(m.conversations)} conversations ({n(m.sent_by_you)} sent by you, {n(m.received)} received)
          </Descriptions.Item>
          <Descriptions.Item label="Dates">
            {day(m.first_at)} to {day(m.last_at)}
          </Descriptions.Item>
          <Descriptions.Item label="New">
            {n(m.new_messages)} messages{m.already_imported ? `, ${n(m.already_imported)} already imported` : ""}
          </Descriptions.Item>
          <Descriptions.Item label="Linked by profile URL">{n(m.matched_contacts)} of your contacts</Descriptions.Item>
          <Descriptions.Item label="To review">
            {n(m.to_review)} people: {n(m.not_connections)} not in your connections, {n(m.conversations_without_url)} conversations with no profile URL
            {m.name_suggestions ? ` (${n(m.name_suggestions)} with a same-name suggestion)` : ""}
          </Descriptions.Item>
          <Descriptions.Item label="More than one other person">{n(m.group_conversations)} conversations</Descriptions.Item>
        </Descriptions>
      )}
      {inv && (
        <Descriptions size="small" column={{ xs: 1, sm: 1, md: 2, lg: 2, xl: 2, xxl: 2 }} bordered title="Invitations">
          <Descriptions.Item label="Invitations">
            {n(inv.invitations)} ({n(inv.sent_by_you)} sent by you, {n(inv.received)} received, {n(inv.with_note)} with a note)
          </Descriptions.Item>
          <Descriptions.Item label="New">{n(inv.new_invitations)}</Descriptions.Item>
          <Descriptions.Item label="With your contacts">{n(inv.matched_contacts)}</Descriptions.Item>
          <Descriptions.Item label="Not connections">{n(inv.not_connections)}</Descriptions.Item>
        </Descriptions>
      )}
      {c && (
        <Descriptions size="small" column={{ xs: 1, sm: 1, md: 2, lg: 2, xl: 2, xxl: 2 }} bordered title="Connections.csv">
          {c.already_imported ? (
            <Descriptions.Item label="Status">This exact file is already imported; it won't be imported again.</Descriptions.Item>
          ) : (
            <>
              <Descriptions.Item label="People">
                {n(c.people)} ({n(c.new_contacts)} new, {n(c.existing_contacts)} already known)
              </Descriptions.Item>
              <Descriptions.Item label="Changed">
                {Object.entries(c.changed)
                  .filter(([, v]) => v > 0)
                  .map(([k, v]) => `${n(v)} ${k}`)
                  .join(", ") || "none"}
              </Descriptions.Item>
              <Descriptions.Item label="Skipped rows">
                {n(c.rows_without_url)} without a profile URL, {n(c.duplicate_rows)} duplicates
              </Descriptions.Item>
              <Descriptions.Item label="Missing">
                {n(c.missing.email)} without email, {n(c.missing.company)} without company
              </Descriptions.Item>
            </>
          )}
        </Descriptions>
      )}
      {later.length > 0 && (
        <Typography.Text type="secondary">
          Recognized for later phases, not imported now: {later.map((l) => `${l.file} (${n(l.rows)} rows, ${l.what})`).join("; ")}.
        </Typography.Text>
      )}
    </Space>
  );
}

function ResultLine({ imp }: { imp: ArchiveImport }) {
  const { messages: m, invitations: inv, connections: c } = imp.result;
  const parts: string[] = [];
  if (m) parts.push(`${n(m.messages_added)} messages added, ${n(m.people_linked)} people linked, ${n(m.sent_to_review)} sent to review`);
  if (inv) parts.push(`${n(inv.invitations_added)} invitations added`);
  if (c?.status === "processing") parts.push("Connections.csv is being imported");
  if (c?.status === "already_imported") parts.push("Connections.csv was already imported");
  if (c?.status === "skipped") parts.push("Connections.csv not imported");
  return <Typography.Text>{parts.join(". ")}.</Typography.Text>;
}

/** Upload the LinkedIn archive, see the preview, apply or discard, and past archive imports (not when compact). */
export function ArchiveImportPanel({ compact = false }: { compact?: boolean }) {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const imports = useQuery({ queryKey: ["archive-imports"], queryFn: api.archiveImports });
  const [importConnections, setImportConnections] = useState(true);
  const pending = imports.data?.find((i) => i.status === "previewed");

  const refresh = () => {
    for (const key of ["archive-imports", "contacts", "contact", "dashboard", "match-reviews", "import-batches"]) {
      void queryClient.invalidateQueries({ queryKey: [key] });
    }
  };
  const fail = (e: unknown) => message.error(e instanceof ApiError ? e.message : "That didn't work. Try again.");
  const upload = useMutation({
    mutationFn: api.uploadArchive,
    onSuccess: (imp) => {
      refresh();
      message.info(imp.status === "applied" ? "This archive was already imported." : "Preview ready. Nothing is imported until you apply it.");
    },
    onError: fail,
  });
  const apply = useMutation({
    mutationFn: (id: string) => api.applyArchive(id, importConnections),
    onSuccess: () => {
      refresh();
      message.success("Archive imported.");
    },
    onError: fail,
  });
  const discard = useMutation({ mutationFn: api.discardArchive, onSuccess: refresh, onError: fail });

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Card size="small">
        <Typography.Paragraph type="secondary" style={{ marginBottom: 12 }}>
          {compact
            ? "Upload the ZIP from LinkedIn's email. You see what's in it before anything is imported. "
            : "Upload the ZIP LinkedIn sends when you request your data (Settings & Privacy, Data privacy, Get a copy of your data). "}
          ConnectIQ reads messages, invitations and Connections.csv. People are linked to your contacts only by an exact profile URL; everyone else waits in Review matches for you
          to decide.
        </Typography.Paragraph>
        <Upload.Dragger
          accept=".zip,application/zip"
          multiple={false}
          showUploadList={false}
          disabled={upload.isPending}
          beforeUpload={(file) => {
            upload.mutate(file);
            return false;
          }}
        >
          <p className="ant-upload-drag-icon">
            <InboxOutlined />
          </p>
          <p className="ant-upload-text">{upload.isPending ? "Reading the archive…" : "Click or drop your LinkedIn archive (.zip)"}</p>
          <p className="ant-upload-hint">Up to 60 MB. Read in memory; the ZIP itself is not stored.</p>
        </Upload.Dragger>
      </Card>

      {pending && (
        <Card
          size="small"
          title={`Preview: ${pending.filename}`}
          extra={<Tag color="gold">Not imported yet</Tag>}
          actions={[
            <Space key="actions" wrap style={{ padding: "0 12px" }}>
              {pending.preview.connections && !pending.preview.connections.already_imported && (
                <Checkbox checked={importConnections} onChange={(e) => setImportConnections(e.target.checked)}>
                  Also import Connections.csv
                </Checkbox>
              )}
              <Button type="primary" loading={apply.isPending} onClick={() => apply.mutate(pending.id)}>
                Apply
              </Button>
              <Popconfirm title="Discard this preview?" onConfirm={() => discard.mutate(pending.id)}>
                <Button loading={discard.isPending}>Discard</Button>
              </Popconfirm>
            </Space>,
          ]}
        >
          {!pending.owner_detected && <Alert type="warning" showIcon message="Your own profile couldn't be found in this archive." style={{ marginBottom: 12 }} />}
          <ArchivePreviewCard imp={pending} />
        </Card>
      )}

      {!compact && (
        <Card size="small" className="section" title={<SectionTitle title={"Archive imports"} description="Each archive you uploaded and what it added." />}>
          <Table<ArchiveImport>
            rowKey="id"
            size="small"
            loading={imports.isFetching}
            dataSource={imports.data}
            pagination={false}
            scroll={{ x: 700 }}
            locale={{ emptyText: "No archive imported yet." }}
            columns={[
              { title: "File", dataIndex: "filename" },
              { title: "Uploaded", render: (_, i) => showDateTime(i.created_at) },
              {
                title: "Status",
                render: (_, i) => <Tag color={i.status === "applied" ? "green" : i.status === "previewed" ? "gold" : "default"}>{i.status}</Tag>,
              },
              { title: "Result", render: (_, i) => (i.status === "applied" ? <ResultLine imp={i} /> : null) },
            ]}
          />
        </Card>
      )}
    </Space>
  );
}
