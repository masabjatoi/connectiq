import { InboxOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Card, Descriptions, Progress, Select, Space, Tag, Typography, Upload as AntUpload } from "antd";
import { useEffect, useState } from "react";

import { ApiError, api } from "../../api/client";
import type { Job, ResultFilters, Upload } from "../../api/types";
import { EMPTY_FILTERS, STATUS_LABEL, filtersFromJob, formatBytes, isActive } from "../../lib/query";
import { FilterControls } from "./FilterControls";
import { ResultsPanel } from "./ResultsPanel";
import { showDate } from "../../lib/dates";

const STATUS_COLOR: Record<Job["status"], string> = { queued: "default", processing: "processing", completed: "success", failed: "error" };

export function WorkspacePage() {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [uploadId, setUploadId] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<ApiError | null>(null);
  const [startFilters, setStartFilters] = useState<ResultFilters>(EMPTY_FILTERS);

  const categories = useQuery({ queryKey: ["categories"], queryFn: api.categories, staleTime: Infinity });
  const levels = useQuery({ queryKey: ["seniority-levels"], queryFn: api.seniorityLevels, staleTime: Infinity });
  const uploads = useQuery({ queryKey: ["uploads"], queryFn: api.uploads });
  const current = useQuery({ queryKey: ["upload", uploadId], queryFn: () => api.getUpload(uploadId!), enabled: !!uploadId });
  const jobId = current.data?.job_id ?? null;
  const job = useQuery({
    queryKey: ["job", jobId],
    queryFn: () => api.job(jobId!),
    enabled: !!jobId,
    // Poll while processing, and while results are being re-classified after a rules change.
    refetchInterval: (q) => (isActive(q.state.data?.status) ? 1000 : q.state.data?.rules_current === false ? 1500 : false),
  });

  // When a job finishes, refresh the upload list so its status is current.
  const jobStatus = job.data?.status;
  useEffect(() => {
    if (jobStatus === "completed" || jobStatus === "failed") void queryClient.invalidateQueries({ queryKey: ["uploads"] });
  }, [jobStatus, queryClient]);

  const uploadFile = useMutation({
    mutationFn: api.upload,
    onSuccess: (u: Upload) => {
      setUploadError(null);
      setUploadId(u.id);
      setStartFilters(EMPTY_FILTERS);
      queryClient.setQueryData(["upload", u.id], u);
      void queryClient.invalidateQueries({ queryKey: ["uploads"] });
      if (u.duplicate) message.info("You uploaded this exact file before; showing it again.");
    },
    onError: (e) => setUploadError(e instanceof ApiError ? e : new ApiError(0, "unknown", "Something went wrong.")),
  });

  const start = useMutation({
    mutationFn: () => api.process(uploadId!, startFilters),
    onSuccess: (j: Job) => {
      queryClient.setQueryData(["job", j.id], j);
      void queryClient.invalidateQueries({ queryKey: ["upload", uploadId] });
    },
    onError: (e) => message.error(e instanceof ApiError ? e.message : "Processing couldn't be started."),
  });

  const retry = useMutation({
    mutationFn: () => api.retry(jobId!),
    onSuccess: (j: Job) => queryClient.setQueryData(["job", j.id], j),
    onError: (e) => message.error(e instanceof ApiError ? e.message : "Retry failed."),
  });

  const remove = useMutation({
    mutationFn: () => api.deleteUpload(uploadId!),
    onSuccess: () => {
      setUploadId(null);
      void queryClient.invalidateQueries({ queryKey: ["uploads"] });
      message.success("The file and its results were deleted.");
    },
  });

  const u = current.data;
  const j = job.data;

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Card
        title="1. Upload a connections CSV"
        extra={
          <Select
            style={{ width: 280 }}
            placeholder="Open a previous file"
            value={uploadId ?? undefined}
            loading={uploads.isPending}
            onChange={(id: string) => {
              setUploadError(null);
              setUploadId(id);
            }}
            options={(uploads.data?.items ?? []).map((item) => ({
              value: item.id,
              label: `${item.filename} (${showDate(item.created_at)})${item.job_status ? ` · ${STATUS_LABEL[item.job_status]}` : ""}`,
            }))}
            aria-label="Open a previous file"
          />
        }
      >
        <AntUpload.Dragger
          accept=".csv"
          multiple={false}
          showUploadList={false}
          disabled={uploadFile.isPending}
          beforeUpload={(file) => {
            uploadFile.mutate(file);
            return false;
          }}
        >
          <p className="ant-upload-drag-icon">
            <InboxOutlined />
          </p>
          <p className="ant-upload-text">{uploadFile.isPending ? "Uploading and checking the file..." : "Click or drag a .csv file here"}</p>
          <p className="ant-upload-hint">LinkedIn: Settings &gt; Data privacy &gt; Get a copy of your data &gt; Connections. Up to 20 MB.</p>
        </AntUpload.Dragger>

        {uploadError && (
          <Alert
            style={{ marginTop: 16 }}
            type="error"
            showIcon
            message="This file can't be used"
            description={uploadError.message}
          />
        )}

        {u && !uploadError && (
          <Descriptions style={{ marginTop: 16 }} size="small" column={{ xs: 1, md: 3 }} bordered>
            <Descriptions.Item label="File">{u.filename}</Descriptions.Item>
            <Descriptions.Item label="Size">{formatBytes(u.size_bytes)}</Descriptions.Item>
            <Descriptions.Item label="Rows">{u.data_rows.toLocaleString()}</Descriptions.Item>
            <Descriptions.Item label="Columns found" span={2}>
              {u.matched_columns.map((c) => (
                <Tag key={c.field}>{c.label}</Tag>
              ))}
            </Descriptions.Item>
            <Descriptions.Item label="Format">
              {u.encoding.toUpperCase()}, {u.delimiter}
            </Descriptions.Item>
            {u.unknown_columns.length > 0 && (
              <Descriptions.Item label="Ignored columns" span={3}>
                {u.unknown_columns.join(", ")}
              </Descriptions.Item>
            )}
          </Descriptions>
        )}
        {u && !uploadError && (
          <Button danger type="link" style={{ paddingLeft: 0, marginTop: 8 }} loading={remove.isPending} onClick={() => remove.mutate()}>
            Delete this file and its results
          </Button>
        )}
      </Card>

      {u && !uploadError && !jobId && (
        <Card title="2. Choose filters and process">
          <Typography.Paragraph type="secondary">
            Every row is processed; these filters decide what the results show first. You can change them on the results.
          </Typography.Paragraph>
          <FilterControls value={startFilters} onChange={setStartFilters} categories={categories.data ?? []} levels={levels.data ?? []} />
          <Button type="primary" size="large" style={{ marginTop: 16 }} loading={start.isPending} onClick={() => start.mutate()}>
            Process file
          </Button>
        </Card>
      )}

      {j && (
        <Card
          title="3. Processing"
          extra={<Tag color={STATUS_COLOR[j.status]}>{STATUS_LABEL[j.status]}</Tag>}
        >
          <Progress percent={j.progress} status={j.status === "failed" ? "exception" : j.status === "completed" ? "success" : "active"} />
          <Typography.Text type="secondary">
            {j.status === "completed"
              ? `${j.valid_rows.toLocaleString()} connections from ${j.total_rows.toLocaleString()} rows. ${j.skipped_rows.toLocaleString()} skipped, ${j.duplicate_rows.toLocaleString()} duplicates.`
              : `${j.processed_rows.toLocaleString()} of ${j.total_rows.toLocaleString()} rows read.`}
          </Typography.Text>
          {j.status === "failed" && (
            <Alert
              style={{ marginTop: 12 }}
              type="error"
              showIcon
              message="Processing failed"
              description={j.error_message}
              action={
                j.retryable ? (
                  <Button onClick={() => retry.mutate()} loading={retry.isPending}>
                    Retry
                  </Button>
                ) : undefined
              }
            />
          )}
          {isActive(j.status) && j.retryable && (
            <Alert
              style={{ marginTop: 12 }}
              type="warning"
              showIcon
              message="This is taking longer than expected."
              action={<Button onClick={() => retry.mutate()}>Retry</Button>}
            />
          )}
        </Card>
      )}

      {j?.status === "completed" && (
        <ResultsPanel
          key={j.id}
          job={j}
          categories={categories.data ?? []}
          levels={levels.data ?? []}
          uploads={uploads.data?.items ?? []}
          initialFilters={filtersFromJob(j.filters)}
        />
      )}
    </Space>
  );
}
