import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Space, Table, Typography } from "antd";
import { useState } from "react";

import { ApiError, api } from "../../api/client";
import type { Category, Job, TitleCount } from "../../api/types";
import { CategoryEditor } from "./CategoryEditor";

interface Props {
  job: Job;
  categories: Category[];
  onShowTitle: (title: string) => void;
}

const NONE: string[] = [];

export function TitlesTab({ job, categories, onShowTitle }: Props) {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [editing, setEditing] = useState<TitleCount | null>(null);
  const titles = useQuery({ queryKey: ["unmatched", job.id], queryFn: () => api.unmatchedTitles(job.id) });

  const fix = useMutation({
    mutationFn: ({ title, cats }: { title: string; cats: string[] }) => api.fixByTitle(job.id, title, cats),
    onSuccess: (result) => {
      setEditing(null);
      message.success(`Updated ${result.updated.toLocaleString()} connections.`);
      void queryClient.invalidateQueries({ queryKey: ["job", job.id] });
      void queryClient.invalidateQueries({ queryKey: ["unmatched", job.id] });
      void queryClient.invalidateQueries({ queryKey: ["connections", job.id] });
      void queryClient.invalidateQueries({ queryKey: ["companies", job.id] });
    },
  });

  const data = titles.data;
  return (
    <>
      {data && (
        <Typography.Paragraph type="secondary">
          {data.connections === 0
            ? "Every job title in this file matched a category."
            : `The rules put ${data.connections.toLocaleString()} connections (${data.titles.toLocaleString()} different titles) in "Other". The most common are below: give a title its categories in one step, or open the people to fix them one by one. Fixes apply to these people in future uploads too.`}
        </Typography.Paragraph>
      )}
      {titles.isError && <Alert type="error" showIcon message={(titles.error as Error).message} />}
      <Table<TitleCount>
        rowKey="title"
        size="middle"
        loading={titles.isFetching}
        dataSource={data?.items ?? []}
        pagination={{ pageSize: 20, showSizeChanger: false }}
        columns={[
          { title: "Job title", dataIndex: "title" },
          { title: "People", dataIndex: "count", width: 90, align: "right", render: (n: number) => n.toLocaleString() },
          {
            title: "Fixed",
            dataIndex: "fixed",
            width: 90,
            align: "right",
            render: (n: number, r) => (n === 0 ? "" : n === r.count ? "All" : n.toLocaleString()),
          },
          {
            title: "",
            key: "actions",
            width: 230,
            render: (_: unknown, r) => (
              <Space>
                <Button size="small" onClick={() => onShowTitle(r.title)}>
                  Show people
                </Button>
                <Button size="small" type="primary" ghost onClick={() => setEditing(r)}>
                  Set categories
                </Button>
              </Space>
            ),
          },
        ]}
      />
      <CategoryEditor
        open={editing !== null}
        heading={editing ? `Categories for "${editing.title}"` : ""}
        scope={
          editing
            ? `Applies to all ${editing.count.toLocaleString()} connections with this exact title in this file, and to these people in your other and future uploads.`
            : ""
        }
        categories={categories.filter((c) => c.key !== "unknown")}
        initial={NONE}
        saving={fix.isPending}
        error={fix.error instanceof ApiError ? fix.error.message : fix.error ? "Something went wrong." : null}
        onSave={(cats) => editing && fix.mutate({ title: editing.title, cats })}
        onClose={() => {
          setEditing(null);
          fix.reset();
        }}
      />
    </>
  );
}
