import { CalendarOutlined, UploadOutlined } from "@ant-design/icons";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Alert, Button, Col, Modal, Row, Select, Space, Tag, Typography, Upload } from "antd";
import { useState } from "react";

import { ApiError, api } from "../../api/client";
import type { ImportResult, Job, PeopleOptions, PersonStatus, ResultFilters } from "../../api/types";
import { toggle } from "../../lib/query";
import { IMPORT_PROBLEMS, STATUS_COLORS } from "./people";

interface Props {
  job: Job;
  filters: ResultFilters;
  setFilters: (f: ResultFilters) => void;
  options: PeopleOptions | undefined;
  /** Bumped when saved details change, so the counts refresh. */
  version: number;
  onImported: () => void;
}

/** Outreach at a glance (click a status to filter), the saved-details filters, and the import. */
export function OutreachBar({ job, filters, setFilters, options, version, onImported }: Props) {
  const [importing, setImporting] = useState(false);
  const summary = useQuery({
    queryKey: ["people-summary", job.id, version],
    queryFn: () => api.peopleSummary(job.id),
  });
  const s = summary.data;
  const dueActive = filters.follow_up_due === true;

  return (
    <div style={{ marginBottom: 16 }}>
      <Space wrap align="center" style={{ marginBottom: 8 }}>
        <Typography.Text strong>Outreach:</Typography.Text>
        {(s?.by_status ?? []).map((st) => (
          <Tag.CheckableTag
            key={st.key}
            checked={filters.status.includes(st.key as PersonStatus)}
            onChange={() => setFilters({ ...filters, status: toggle(filters.status, st.key) as PersonStatus[] })}
            style={{ border: "1px solid #d9d9d9", padding: "2px 10px" }}
          >
            <Tag color={STATUS_COLORS[st.key as PersonStatus]} style={{ marginInlineEnd: 4 }}>
              {st.label}
            </Tag>
            <b>{st.count.toLocaleString()}</b>
          </Tag.CheckableTag>
        ))}
        <Tag.CheckableTag
          checked={dueActive}
          onChange={() => setFilters({ ...filters, follow_up_due: dueActive ? undefined : true })}
          style={{ border: "1px solid #d9d9d9", padding: "2px 10px" }}
        >
          <CalendarOutlined /> Follow-ups due: <b>{(s?.follow_ups_due ?? 0).toLocaleString()}</b>
        </Tag.CheckableTag>
        <Button size="small" icon={<UploadOutlined />} onClick={() => setImporting(true)}>
          Import details
        </Button>
      </Space>
      {s && s.tracked_not_in_file > 0 && (
        <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
          {s.tracked_not_in_file === 1
            ? "1 person you saved details for isn't in this file. "
            : `${s.tracked_not_in_file.toLocaleString()} people you saved details for aren't in this file. `}
          Saved details are kept and show again in any upload that contains them.
        </Typography.Paragraph>
      )}

      <Row gutter={[12, 12]}>
        <Col xs={24} md={8}>
          <label className="ciq-label">Country</label>
          <Select
            mode="multiple"
            allowClear
            placeholder="Any country"
            style={{ width: "100%" }}
            value={filters.country}
            options={(options?.countries ?? []).map((c) => ({ value: c.value, label: `${c.value} (${c.count})` }))}
            onChange={(country: string[]) => setFilters({ ...filters, country })}
            notFoundContent="Save or import a country for someone first"
            aria-label="Country"
          />
        </Col>
        <Col xs={24} md={8}>
          <label className="ciq-label">Tags</label>
          <Select
            mode="multiple"
            allowClear
            placeholder="Any tag"
            style={{ width: "100%" }}
            value={filters.tags}
            options={(options?.tags ?? []).map((t) => ({ value: t.value, label: `${t.value} (${t.count})` }))}
            onChange={(tags: string[]) => setFilters({ ...filters, tags })}
            notFoundContent="No tags saved yet"
            aria-label="Tags"
          />
        </Col>
        <Col xs={24} md={8}>
          <label className="ciq-label">Notes</label>
          <Select
            style={{ width: "100%" }}
            value={filters.has_notes === undefined ? "any" : filters.has_notes ? "with" : "without"}
            options={[
              { value: "any", label: "Any" },
              { value: "with", label: "With notes" },
              { value: "without", label: "Without notes" },
            ]}
            onChange={(v) => setFilters({ ...filters, has_notes: v === "any" ? undefined : v === "with" })}
            aria-label="Notes"
          />
        </Col>
      </Row>

      <ImportModal
        open={importing}
        onClose={() => setImporting(false)}
        onImported={() => {
          onImported();
        }}
      />
    </div>
  );
}

function ImportModal({ open, onClose, onImported }: { open: boolean; onClose: () => void; onImported: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const run = useMutation({
    mutationFn: (f: File) => api.importPeople(f),
    onSuccess: () => onImported(),
  });
  const close = () => {
    setFile(null);
    run.reset();
    onClose();
  };
  return (
    <Modal
      open={open}
      title="Import details about people"
      onCancel={close}
      footer={
        run.data
          ? [
              <Button key="done" type="primary" onClick={close}>
                Done
              </Button>,
            ]
          : [
              <Button key="cancel" onClick={close}>
                Cancel
              </Button>,
              <Button key="import" type="primary" disabled={!file} loading={run.isPending} onClick={() => file && run.mutate(file)}>
                Import
              </Button>,
            ]
      }
    >
      {!run.data && (
        <>
          <Typography.Paragraph>
            A CSV with a <b>Profile URL</b> column and any of: Country, Location, Status, Score, Tags, Notes, Next Follow-up, Last
            Contacted. People are matched by their LinkedIn profile URL, the same way across all your uploads.
          </Typography.Paragraph>
          <Typography.Paragraph type="secondary">
            It only adds: empty cells never clear anything, notes are added below your notes, tags are added to your tags, and a
            "Not contacted" status never undoes one you saved. The Export CSV from Results has these columns, so you can edit an
            export and import it back.
          </Typography.Paragraph>
          <Upload.Dragger
            accept=".csv,text/csv"
            maxCount={1}
            beforeUpload={(f) => {
              setFile(f);
              run.reset();
              return false;
            }}
            onRemove={() => setFile(null)}
            fileList={file ? [{ uid: "1", name: file.name, status: "done" }] : []}
          >
            <p>Drop a CSV here, or click to choose one</p>
          </Upload.Dragger>
        </>
      )}
      {run.isError && (
        <Alert style={{ marginTop: 12 }} type="error" showIcon message={run.error instanceof ApiError ? run.error.message : "Something went wrong."} />
      )}
      {run.data && <ImportSummary result={run.data} />}
    </Modal>
  );
}

function ImportSummary({ result }: { result: ImportResult }) {
  const problems = Object.entries(result.problems);
  return (
    <>
      <Alert
        type="success"
        showIcon
        message={`${result.rows.toLocaleString()} rows read: ${result.created.toLocaleString()} people added, ${result.updated.toLocaleString()} updated, ${result.unchanged.toLocaleString()} already up to date.`}
        description={`${result.in_your_files.toLocaleString()} of them are in your processed files. The others are kept and show up when a later export contains them.`}
      />
      <Typography.Paragraph style={{ marginTop: 12, marginBottom: 4 }}>Columns used: {result.columns.join(", ")}</Typography.Paragraph>
      {result.ignored_columns.length > 0 && (
        <Typography.Paragraph type="secondary">Ignored columns: {result.ignored_columns.join(", ")}</Typography.Paragraph>
      )}
      {problems.length > 0 && (
        <ul style={{ paddingLeft: 18 }}>
          {problems.map(([code, n]) => (
            <li key={code}>
              {n.toLocaleString()} {IMPORT_PROBLEMS[code] ?? "rows had a problem"}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
