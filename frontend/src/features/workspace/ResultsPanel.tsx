import { DownloadOutlined, EditOutlined, FileTextOutlined, LinkOutlined, SearchOutlined } from "@ant-design/icons";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Card, Collapse, Input, Space, Table, Tabs, Tag, Tooltip, Typography } from "antd";
import type { TableProps } from "antd";
import { useEffect, useMemo, useState } from "react";

import { ApiError, api } from "../../api/client";
import type { Category, Connection, Job, ResultFilters, RowIssue, SortState, Upload } from "../../api/types";
import { EMPTY_FILTERS, toggle } from "../../lib/query";
import { useDebounced } from "../../lib/useDebounced";
import { CategoryEditor } from "./CategoryEditor";
import { ChangesTab } from "./ChangesTab";
import { ChatTab } from "./ChatTab";
import { CompaniesTab } from "./CompaniesTab";
import { FilterControls } from "./FilterControls";
import { OutreachBar } from "./OutreachBar";
import { OverviewTab } from "./OverviewTab";
import { PersonDrawer } from "./PersonDrawer";
import { STATUS_COLORS, isDue } from "./people";
import { ResearchDrawer, type ResearchTarget } from "./ResearchDrawer";
import { RulesTab } from "./RulesTab";

interface Props {
  job: Job;
  categories: Category[];
  levels: Category[];
  uploads: Upload[];
  initialFilters: ResultFilters;
}

type TabKey = "connections" | "overview" | "companies" | "changes" | "rules" | "chat";

const PAGE_SIZE = 50;
const SORTABLE: Record<string, NonNullable<SortState["sort"]>> = {
  full_name: "name",
  company: "company",
  position: "position",
  connected_on: "connected_on",
  follow_up: "follow_up",
  score: "score",
};

export function ResultsPanel({ job, categories, levels, uploads, initialFilters }: Props) {
  const [tab, setTab] = useState<TabKey>("connections");
  const [filters, setFilters] = useState<ResultFilters>(initialFilters);
  const [search, setSearch] = useState(initialFilters.q ?? "");
  const q = useDebounced(search, 300);
  const effective = useMemo(() => ({ ...filters, q: q || undefined }), [filters, q]);
  const [sort, setSort] = useState<SortState>({});

  // Other tabs open the Connections tab with a fresh filter.
  const show = (next: Partial<ResultFilters>, text = "") => {
    setFilters({ ...EMPTY_FILTERS, ...next });
    setSearch(text);
    setTab("connections");
  };

  return (
    <Card
      title="Results"
      extra={
        <Button icon={<DownloadOutlined />} href={api.exportUrl(job.id, effective, sort)}>
          Export CSV
        </Button>
      }
    >
      {!job.rules_current && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message="Applying your latest rules to all your files. The numbers below update in a moment."
        />
      )}
      <Tabs
        activeKey={tab}
        onChange={(k) => setTab(k as TabKey)}
        destroyInactiveTabPane={false}
        items={[
          {
            key: "connections",
            label: "Connections",
            children: (
              <ConnectionsTab
                job={job}
                categories={categories}
                levels={levels}
                filters={filters}
                setFilters={setFilters}
                search={search}
                setSearch={setSearch}
                effective={effective}
                sort={sort}
                setSort={setSort}
              />
            ),
          },
          {
            key: "overview",
            label: "Overview",
            children: (
              <OverviewTab
                job={job}
                onPickCategory={(key) => show({ categories: [key] })}
                onPickLevel={(key) => show({ seniority: [key] })}
              />
            ),
          },
          {
            key: "companies",
            label: "Companies",
            children: (
              <CompaniesTab job={job} categories={categories} onPickCompany={(name, only) => show({ company_is: name, categories: only })} />
            ),
          },
          { key: "changes", label: "Changes", children: <ChangesTab job={job} uploads={uploads} /> },
          {
            key: "rules",
            label: "Rules",
            children: (
              <RulesTab job={job} categories={categories} levels={levels} onShowTitle={(title) => show({ categories: ["other"] }, title)} />
            ),
          },
          { key: "chat", label: "Chat", children: <ChatTab job={job} /> },
        ]}
      />
    </Card>
  );
}

interface ConnectionsTabProps {
  job: Job;
  categories: Category[];
  levels: Category[];
  filters: ResultFilters;
  setFilters: (f: ResultFilters) => void;
  search: string;
  setSearch: (s: string) => void;
  effective: ResultFilters;
  sort: SortState;
  setSort: (s: SortState) => void;
}

function ConnectionsTab({ job, categories, levels, filters, setFilters, search, setSearch, effective, sort, setSort }: ConnectionsTabProps) {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Connection | null>(null);
  const [researching, setResearching] = useState<ResearchTarget | null>(null);
  const [detailsOf, setDetailsOf] = useState<Connection | null>(null);
  const [peopleVersion, setPeopleVersion] = useState(0);
  const peopleOptions = useQuery({ queryKey: ["people-options", peopleVersion], queryFn: api.peopleOptions, placeholderData: keepPreviousData });
  const statusLabels = useMemo(
    () => Object.fromEntries((peopleOptions.data?.statuses ?? []).map((st) => [st.key, st.label])),
    [peopleOptions.data],
  );
  const today = new Date().toISOString().slice(0, 10);
  const peopleChanged = () => {
    setPeopleVersion((v) => v + 1);
    void queryClient.invalidateQueries({ queryKey: ["connections", job.id] });
  };
  const assist = useQuery({ queryKey: ["assist-status"], queryFn: api.assistStatus, staleTime: 60_000 });
  const canResearch = assist.data?.research === true;
  const labels = useMemo(() => Object.fromEntries(categories.map((c) => [c.key, c.label])), [categories]);
  const levelLabels = useMemo(() => Object.fromEntries(levels.map((l) => [l.key, l.label])), [levels]);

  useEffect(() => setPage(1), [effective, sort]);

  const rows = useQuery({
    queryKey: ["connections", job.id, job.rules_version, effective, sort, page],
    queryFn: () => api.connections(job.id, effective, sort, page, PAGE_SIZE),
    placeholderData: keepPreviousData,
  });

  const refresh = () => {
    for (const key of ["job", "connections", "unmatched", "companies", "changes", "change-list", "stats"]) {
      void queryClient.invalidateQueries({ queryKey: [key, job.id] });
    }
  };
  const save = useMutation({
    mutationFn: ({ id, cats }: { id: string; cats: string[] }) => api.fixCategories(job.id, id, cats),
    onSuccess: () => {
      setEditing(null);
      message.success("Saved. This person keeps these categories in your other and future uploads.");
      refresh();
    },
  });
  const reset = useMutation({
    mutationFn: (id: string) => api.resetCategories(job.id, id),
    onSuccess: () => {
      setEditing(null);
      message.success("Back to the automatic categories.");
      refresh();
    },
  });
  const failure = save.error ?? reset.error;

  const columns: TableProps<Connection>["columns"] = [
    {
      title: "Name",
      dataIndex: "full_name",
      sorter: true,
      render: (v: string | null, record) =>
        v ? (
          <Space size={2}>
            {v}
            {canResearch && (
              <Tooltip title="Research this person and their company on the web">
                <Button
                  size="small"
                  type="text"
                  icon={<SearchOutlined />}
                  aria-label={`Research ${v}`}
                  onClick={() => setResearching({ id: record.id, name: v })}
                />
              </Tooltip>
            )}
          </Space>
        ) : (
          <Typography.Text type="secondary">No name</Typography.Text>
        ),
    },
    {
      title: "Status",
      key: "status",
      width: 170,
      render: (_: unknown, record) => {
        const p = record.person;
        const statusKey = p?.status ?? "not_contacted";
        return (
          <Space size={2}>
            <Tag color={STATUS_COLORS[statusKey]}>{statusLabels[statusKey] ?? statusKey}</Tag>
            <Tooltip title={record.profile_url ? "Notes, status, follow-up and contact history" : "No profile URL: details can't be saved"}>
              <Button
                size="small"
                type="text"
                icon={<FileTextOutlined style={p?.has_notes ? { color: "#1677ff" } : undefined} />}
                aria-label={`Details of ${record.full_name ?? "this connection"}`}
                disabled={!record.profile_url}
                onClick={() => setDetailsOf(record)}
              />
            </Tooltip>
          </Space>
        );
      },
    },
    { title: "Position", dataIndex: "position", sorter: true, render: (v: string | null) => v ?? "" },
    { title: "Company", dataIndex: "company", sorter: true, render: (v: string | null) => v ?? "" },
    { title: "Seniority", dataIndex: "seniority", width: 150, render: (v: string) => levelLabels[v] ?? v },
    {
      title: "Categories",
      dataIndex: "categories",
      width: 260,
      render: (keys: string[], record) => (
        <Space size={[0, 4]} wrap>
          {keys.map((k) => (
            <Tag key={k} color={record.categories_overridden ? "blue" : undefined}>
              {labels[k] ?? k}
            </Tag>
          ))}
          <Tooltip title={record.categories_overridden ? "Fixed by you. Click to change or undo." : "Fix the categories"}>
            <Button
              size="small"
              type="text"
              icon={<EditOutlined />}
              aria-label={`Fix categories of ${record.full_name ?? "this connection"}`}
              onClick={() => setEditing(record)}
            />
          </Tooltip>
        </Space>
      ),
    },
    { title: "Country", key: "country", width: 130, render: (_: unknown, record) => record.person?.country ?? "" },
    {
      title: "Follow-up",
      key: "follow_up",
      sorter: true,
      width: 120,
      render: (_: unknown, record) => {
        const date = record.person?.next_follow_up;
        if (!date) return "";
        const closed = record.person?.status === "not_interested" || record.person?.status === "do_not_contact";
        return isDue(date, today) && !closed ? <Tag color="orange">{date}</Tag> : date;
      },
    },
    { title: "Score", key: "score", sorter: true, width: 90, render: (_: unknown, record) => record.person?.score ?? "" },
    {
      title: "Tags",
      key: "tags",
      width: 160,
      render: (_: unknown, record) => (
        <Space size={[0, 4]} wrap>
          {(record.person?.tags ?? []).map((t) => (
            <Tag key={t}>{t}</Tag>
          ))}
        </Space>
      ),
    },
    { title: "Connected on", dataIndex: "connected_on", sorter: true, width: 130, render: (v: string | null) => v ?? "" },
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
    <>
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
      <FilterControls value={filters} onChange={setFilters} categories={categories} levels={levels} showMissing />
      <div style={{ marginTop: 16 }}>
        <OutreachBar
          job={job}
          filters={filters}
          setFilters={setFilters}
          options={peopleOptions.data}
          version={peopleVersion}
          onImported={peopleChanged}
        />
      </div>
      {filters.company_is && (
        <Tag closable color="blue" style={{ marginTop: 12 }} onClose={() => setFilters({ ...filters, company_is: undefined })}>
          Company: {filters.company_is}
        </Tag>
      )}

      {rows.isError && <Alert style={{ marginTop: 12 }} type="error" showIcon message={(rows.error as Error).message} />}

      <Table<Connection>
        style={{ marginTop: 16 }}
        rowKey="id"
        size="middle"
        scroll={{ x: 1800 }}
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
          const key = s?.order ? (SORTABLE[String(s.columnKey)] ?? SORTABLE[String(s.field)]) : undefined;
          const nextSort: SortState = key ? { sort: key, order: s?.order === "descend" ? "desc" : "asc" } : {};
          if (nextSort.sort !== sort.sort || nextSort.order !== sort.order) setSort(nextSort);
          else setPage(pagination.current ?? 1);
        }}
      />

      {job.skipped_rows + job.duplicate_rows + job.warning_rows > 0 && <IssuesList jobId={job.id} job={job} />}

      <ResearchDrawer jobId={job.id} target={researching} onClose={() => setResearching(null)} />
      <PersonDrawer
        jobId={job.id}
        connection={detailsOf}
        options={peopleOptions.data}
        onClose={() => setDetailsOf(null)}
        onChanged={peopleChanged}
      />

      <CategoryEditor
        open={editing !== null}
        heading={editing ? `Categories for ${editing.full_name ?? "this connection"}` : ""}
        scope={
          editing?.profile_url
            ? "Applies to this person in all your uploads, including ones you upload later."
            : "This row has no profile URL, so the fix applies to this row only."
        }
        categories={categories.filter((c) => c.key !== "unknown" || editing?.categories.includes("unknown"))}
        initial={editing?.categories ?? []}
        automatic={editing?.categories_overridden ? editing.auto_categories : undefined}
        saving={save.isPending || reset.isPending}
        error={failure instanceof ApiError ? failure.message : failure ? "Something went wrong." : null}
        onSave={(cats) => editing && save.mutate({ id: editing.id, cats })}
        onReset={editing?.categories_overridden ? () => reset.mutate(editing.id) : undefined}
        onClose={() => {
          setEditing(null);
          save.reset();
          reset.reset();
        }}
      />
    </>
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
