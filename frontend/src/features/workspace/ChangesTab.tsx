import { LinkOutlined } from "@ant-design/icons";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Alert, Col, Empty, Row, Segmented, Select, Skeleton, Statistic, Table, Typography } from "antd";
import { useEffect, useState } from "react";

import { api } from "../../api/client";
import type { ChangeKind, Connection, Job, Upload } from "../../api/types";
import { showDate } from "../../lib/dates";

interface Props {
  job: Job;
  uploads: Upload[];
}

export function ChangesTab({ job, uploads }: Props) {
  const [against, setAgainst] = useState<string | undefined>(undefined);
  const [kind, setKind] = useState<ChangeKind>("added");
  const [page, setPage] = useState(1);
  useEffect(() => setPage(1), [against, kind]);

  const choices = uploads.filter((u) => u.job_id && u.job_id !== job.id && u.job_status === "completed");
  const summary = useQuery({
    queryKey: ["changes", job.id, job.rules_version, against],
    queryFn: () => api.changes(job.id, against),
  });
  const base = summary.data?.base;
  const list = useQuery({
    queryKey: ["change-list", job.id, job.rules_version, against, kind, page],
    queryFn: () => api.changeList(job.id, kind, page, against),
    enabled: !!base,
    placeholderData: keepPreviousData,
  });

  return (
    <>
      <Row gutter={[12, 12]} align="bottom" style={{ marginBottom: 16 }}>
        <Col xs={24} md={14}>
          <label className="ciq-label">Compare this file with</label>
          <Select
            style={{ width: "100%" }}
            value={against ?? "previous"}
            onChange={(v: string) => setAgainst(v === "previous" ? undefined : v)}
            options={[
              { value: "previous", label: "The upload just before this one" },
              ...choices.map((u) => ({
                value: u.job_id as string,
                label: `${u.filename} (uploaded ${showDate(u.created_at)})`,
              })),
            ]}
            aria-label="Compare this file with"
          />
        </Col>
      </Row>

      {summary.isError && <Alert type="error" showIcon message={(summary.error as Error).message} />}
      {summary.isPending && <Skeleton active />}
      {summary.data && !base && (
        <Empty
          description={
            choices.length === 0
              ? "There's no other processed file to compare with. Upload a newer LinkedIn export later to see who's new and who's gone."
              : "No file was uploaded before this one. Choose a file above to compare with."
          }
        />
      )}
      {summary.data && base && (
        <>
          <Typography.Paragraph type="secondary">
            Compared with <b>{base.filename}</b>, uploaded {showDate(base.uploaded_at)} ({base.connections.toLocaleString()}{" "}
            connections). People are matched by their LinkedIn profile URL.
          </Typography.Paragraph>
          <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
            <Col xs={12} md={6}>
              <Statistic title="New in this file" value={summary.data.added} />
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="No longer in this file" value={summary.data.removed} />
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="In both" value={summary.data.in_both} />
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="Can't be matched (no URL)" value={summary.data.without_url} />
            </Col>
          </Row>
          <Segmented
            value={kind}
            onChange={(v) => setKind(v as ChangeKind)}
            options={[
              { label: `New (${summary.data.added.toLocaleString()})`, value: "added" },
              { label: `No longer there (${summary.data.removed.toLocaleString()})`, value: "removed" },
            ]}
            style={{ marginBottom: 12 }}
          />
          <Table<Connection>
            rowKey="id"
            size="middle"
            scroll={{ x: 800 }}
            loading={list.isFetching}
            dataSource={list.data?.items ?? []}
            locale={{ emptyText: kind === "added" ? "Nobody new." : "Nobody left." }}
            pagination={{ current: page, pageSize: 20, total: list.data?.total ?? 0, onChange: setPage, showSizeChanger: false }}
            columns={[
              { title: "Name", dataIndex: "full_name", render: (v: string | null) => v ?? "" },
              { title: "Position", dataIndex: "position", render: (v: string | null) => v ?? "" },
              { title: "Company", dataIndex: "company", render: (v: string | null) => v ?? "" },
              { title: "Connected on", dataIndex: "connected_on", width: 130, render: (v: string | null) => v ?? "" },
              {
                title: "Profile",
                dataIndex: "profile_url",
                width: 90,
                render: (url: string | null) =>
                  url ? (
                    <a href={url} target="_blank" rel="noopener noreferrer">
                      <LinkOutlined /> Open
                    </a>
                  ) : (
                    ""
                  ),
              },
            ]}
          />
          {kind === "removed" && (
            <Typography.Paragraph type="secondary">
              Someone can be missing because they removed the connection, you did, or they closed or hid their profile.
            </Typography.Paragraph>
          )}
        </>
      )}
    </>
  );
}
