import { DownloadOutlined, LinkOutlined } from "@ant-design/icons";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Alert, Button, Card, Collapse, Input, Space, Table, Tag, Typography } from "antd";
import type { TableProps } from "antd";
import { useEffect, useMemo, useState } from "react";

import { api } from "../../api/client";
import type { Category, Connection, Job, ResultFilters, RowIssue, SortState } from "../../api/types";
import { toggle } from "../../lib/query";
import { FilterControls } from "./FilterControls";

interface Props {
  job: Job;
  categories: Category[];
  initialFilters: ResultFilters;
}

const PAGE_SIZE = 50;
const SORTABLE: Record<string, NonNullable<SortState["sort"]>> = {
  full_name: "name",
  company: "company",
  position: "position",
  connected_on: "connected_on",
};

function useDebounced<T>(value: T, ms: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return debounced;
}

export function ResultsPanel({ job, categories, initialFilters }: Props) {
  const [filters, setFilters] = useState<ResultFilters>(initialFilters);
  const [search, setSearch] = useState(initialFilters.q ?? "");
  const [sort, setSort] = useState<SortState>({});
  const [page, setPage] = useState(1);
  const q = useDebounced(search, 300);
  const effective = useMemo(() => ({ ...filters, q: q || undefined }), [filters, q]);
  const labels = useMemo(() => Object.fromEntries(categories.map((c) => [c.key, c.label])), [categories]);

  useEffect(() => setPage(1), [effective, sort]);

  const rows = useQuery({
    queryKey: ["connections", job.id, effective, sort, page],
    queryFn: () => api.connections(job.id, effective, sort, page, PAGE_SIZE),
    placeholderData: keepPreviousData,
  });

  const columns: TableProps<Connection>["columns"] = [
    { title: "Name", dataIndex: "full_name", sorter: true, render: (v: string | null) => v ?? <Typography.Text type="secondary">No name</Typography.Text> },
    { title: "Position", dataIndex: "position", sorter: true, render: (v: string | null) => v ?? "" },
    { title: "Company", dataIndex: "company", sorter: true, render: (v: string | null) => v ?? "" },
    { title: "Connected on", dataIndex: "connected_on", sorter: true, width: 130, render: (v: string | null) => v ?? "" },
    {
      title: "Categories",
      dataIndex: "categories",
      render: (keys: string[]) => keys.map((k) => <Tag key={k}>{labels[k] ?? k}</Tag>),
    },
    { title: "Email", dataIndex: "email", render: (v: string | null) => v ?? "" },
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
  ];

  return (
    <Card
      title="Results"
      extra={
        <Button icon={<DownloadOutlined />} href={api.exportUrl(job.id, effective, sort)}>
          Export CSV
        </Button>
      }
    >
      <Space wrap style={{ marginBottom: 16 }}>
        {job.category_counts
          .filter((c) => c.count > 0)
          .map((c) => (
            <Tag.CheckableTag
              key={c.key}
              checked={filters.categories.includes(c.key)}
              onChange={() => setFilters({ ...filters, categories: toggle(filters.categories, c.key) })}
              style={{ border: "1px solid #d9d9d9", padding: "2px 10px" }}
            >
              {c.label}: <b>{c.count.toLocaleString()}</b>
            </Tag.CheckableTag>
          ))}
      </Space>

      <Input.Search
        allowClear
        placeholder="Search name, position or company"
        value={search}
        maxLength={100}
        onChange={(e) => setSearch(e.target.value)}
        style={{ marginBottom: 12 }}
        aria-label="Search results"
      />
      <FilterControls value={filters} onChange={setFilters} categories={categories} showMissing />

      {rows.isError && <Alert style={{ marginTop: 12 }} type="error" showIcon message={(rows.error as Error).message} />}

      <Table<Connection>
        style={{ marginTop: 16 }}
        rowKey="id"
        size="middle"
        scroll={{ x: 1000 }}
        loading={rows.isFetching}
        columns={columns}
        dataSource={rows.data?.items ?? []}
        locale={{ emptyText: "No connections match these filters." }}
        pagination={{
          current: page,
          pageSize: PAGE_SIZE,
          total: rows.data?.total ?? 0,
          showSizeChanger: false,
          showTotal: (total) => `${total.toLocaleString()} connections`,
        }}
        onChange={(pagination, _filters, sorter) => {
          const s = Array.isArray(sorter) ? sorter[0] : sorter;
          const key = s?.order ? SORTABLE[String(s.field)] : undefined;
          const nextSort: SortState = key ? { sort: key, order: s?.order === "descend" ? "desc" : "asc" } : {};
          if (nextSort.sort !== sort.sort || nextSort.order !== sort.order) setSort(nextSort);
          else setPage(pagination.current ?? 1);
        }}
      />

      {job.skipped_rows + job.duplicate_rows + job.warning_rows > 0 && <IssuesList jobId={job.id} job={job} />}
    </Card>
  );
}

function IssuesList({ jobId, job }: { jobId: string; job: Job }) {
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState(false);
  const issues = useQuery({
    queryKey: ["issues", jobId, page],
    queryFn: () => api.issues(jobId, page),
    enabled: open,
    placeholderData: keepPreviousData,
  });
  const title = `Rows with problems: ${job.skipped_rows.toLocaleString()} skipped, ${job.duplicate_rows.toLocaleString()} duplicates, ${job.warning_rows.toLocaleString()} with warnings`;
  return (
    <Collapse
      style={{ marginTop: 16 }}
      onChange={(keys) => setOpen((Array.isArray(keys) ? keys : [keys]).length > 0)}
      items={[
        {
          key: "issues",
          label: title,
          children: (
            <Table<RowIssue>
              rowKey={(r) => `${r.row_number}-${r.code}`}
              size="small"
              loading={issues.isFetching}
              dataSource={issues.data?.items ?? []}
              columns={[
                { title: "Row in file", dataIndex: "row_number", width: 110 },
                { title: "Problem", dataIndex: "message" },
              ]}
              pagination={{ current: page, pageSize: 20, total: issues.data?.total ?? 0, onChange: setPage, showSizeChanger: false }}
            />
          ),
        },
      ]}
    />
  );
}
