import { useQuery } from "@tanstack/react-query";
import {
  Alert,
  Badge,
  Button,
  Card,
  DatePicker,
  Grid,
  Input,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { api } from "../../api/client";
import { mainScroller } from "../../app/AppShell";
import type {
  ContactQuery,
  ContactRow,
  FieldName,
  FieldState,
} from "../../api/types";
import {
  FIELD_LABEL,
  STATE_COLOR,
  STATE_HELP,
  STATE_LABEL,
  stateOf,
} from "../../lib/provenance";
import { useDebounced } from "../../lib/useDebounced";
import { PageHeader } from "../../components/PageHeader";
import { showDate } from "../../lib/dates";

const PAGE_SIZE = 50;

/** The filters live in the URL, so a view can be bookmarked and the dashboard can link to it. */
function queryFrom(params: URLSearchParams): ContactQuery {
  const list = (key: string) => params.getAll(key).filter(Boolean);
  const bool = (key: string) =>
    params.get(key) === null ? undefined : params.get(key) === "true";
  return {
    q: params.get("q") ?? undefined,
    categories: list("categories"),
    seniority: list("seniority"),
    company_id: params.get("company_id") ?? undefined,
    country: list("country"),
    city: list("city"),
    has_email: bool("has_email"),
    missing: list("missing") as FieldName[],
    field: (params.get("field") as FieldName | null) ?? undefined,
    state: (params.get("state") as FieldState | null) ?? undefined,
    in_latest_import: bool("in_latest_import"),
    has_messages: bool("has_messages"),
    replied: bool("replied"),
    industry: list("industry"),
    outreach: list("outreach"),
    connected_from: params.get("connected_from") ?? undefined,
    connected_to: params.get("connected_to") ?? undefined,
    sort: params.get("sort") ?? undefined,
    order: (params.get("order") as "asc" | "desc" | null) ?? undefined,
    page: Number(params.get("page") ?? 1) || 1,
  };
}

function Value({
  row,
  field,
  value,
}: {
  row: ContactRow;
  field: FieldName;
  value: string | null;
}) {
  const state = stateOf(row.field_status, field);
  if (!value)
    return (
      <Typography.Text type="secondary">
        {state === "conflicting" ? "Conflicting" : "Unknown"}
      </Typography.Text>
    );
  return (
    <Space size={[4, 2]} wrap>
      <span>{value}</span>
      {state !== "unverified" && (
        <Tooltip title={STATE_HELP[state]}>
          <Tag color={STATE_COLOR[state]} style={{ marginInlineEnd: 0 }}>
            {STATE_LABEL[state]}
          </Tag>
        </Tooltip>
      )}
    </Space>
  );
}

export function ContactsPage() {
  const [params, setParams] = useSearchParams();
  const query = queryFrom(params);
  const [search, setSearch] = useState(query.q ?? "");
  const [showFilters, setShowFilters] = useState(false);
  const [showMore, setShowMore] = useState(false);
  const debounced = useDebounced(search, 300);
  const categories = useQuery({
    queryKey: ["categories"],
    queryFn: api.categories,
    staleTime: Infinity,
  });
  const levels = useQuery({
    queryKey: ["seniority-levels"],
    queryFn: api.seniorityLevels,
    staleTime: Infinity,
  });
  const facets = useQuery({
    queryKey: ["contact-facets"],
    queryFn: api.contactFacets,
    staleTime: 60_000,
  });
  const contacts = useQuery({
    queryKey: ["contacts", query],
    queryFn: () => api.contacts({ ...query, page_size: PAGE_SIZE }),
    placeholderData: (prev) => prev,
  });

  const update = (changes: Record<string, string | string[] | undefined>) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      next.delete(key);
      if (Array.isArray(value)) value.forEach((v) => next.append(key, v));
      else if (value) next.set(key, value);
    }
    if (!("page" in changes)) next.delete("page");
    setParams(next, { replace: true });
  };

  useEffect(() => {
    if ((debounced || undefined) !== query.q)
      update({ q: debounced || undefined });
  }, [debounced]); // only when the typed search settles

  const filtered = [...params.keys()].some(
    (k) => !["sort", "order", "page"].includes(k),
  );
  const countryOptions = (facets.data?.countries ?? [])
    .slice()
    .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name))
    .map((c) => ({
      value: c.name,
      label: c.name,
      count: c.count,
      search: `${c.name} ${c.code}`,
    }));
  // Cities of the chosen countries (all cities when no country is chosen), most people first.
  const cityOptions = (facets.data?.cities ?? [])
    .filter((c) => !query.country?.length || (c.country !== null && query.country.includes(c.country)))
    .map((c) => ({
      value: c.name,
      label: c.name,
      count: c.count,
      country: c.country,
      search: `${c.name} ${c.country ?? ""}`,
    }));
  const screens = Grid.useBreakpoint();
  const narrow = !screens.md;
  const wide = !!screens.xxl;
  const extra = [
    "country",
    "city",
    "industry",
    "outreach",
    "connected_from",
    "connected_to",
    "has_email",
    "categories",
    "seniority",
    "missing",
    "in_latest_import",
    "has_messages",
    "replied",
  ].filter((k) => params.has(k)).length;
  // The filters used most stay in view; the rest open with "More filters" (and open by themselves when one is set).
  const moreSet = ["connected_from", "connected_to", "has_email", "categories", "seniority", "missing", "in_latest_import", "has_messages", "replied"].filter((k) =>
    params.has(k),
  ).length;
  const moreOpen = narrow || showMore || moreSet > 0;
  const label = (key: string) =>
    categories.data?.find((c) => c.key === key)?.label ?? key;
  const columns: ColumnsType<ContactRow> = [
    {
      title: "Name",
      key: "name",
      sorter: true,
      sortOrder:
        query.sort === "name"
          ? query.order === "desc"
            ? "descend"
            : "ascend"
          : null,
      render: (_, r) => (
        <Space direction="vertical" size={0}>
          <Link to={`/connections/${r.id}`}>
            {r.full_name ?? "(no name yet)"}
          </Link>
          {!r.in_latest_import && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              Not in your latest export
            </Typography.Text>
          )}
        </Space>
      ),
    },
    {
      title: "Position",
      key: "position",
      sorter: true,
      render: (_, r) => <Value row={r} field="position" value={r.position} />,
    },
    {
      title: "Company",
      key: "company",
      sorter: true,
      render: (_, r) =>
        r.company_id ? (
          <Link to={`/companies/${r.company_id}`}>
            <Value row={r} field="company" value={r.company_name} />
          </Link>
        ) : (
          <Value row={r} field="company" value={r.company_name} />
        ),
    },
    {
      title: "Country",
      key: "country",
      width: 150,
      sorter: true,
      render: (_, r) => <Value row={r} field="country" value={r.country} />,
    },
    {
      title: "City",
      key: "city",
      width: 140,
      sorter: true,
      render: (_, r) => <Value row={r} field="city" value={r.city} />,
    },
    {
      title: "Categories",
      key: "categories",
      responsive: ["xxl"], // on the person page; hidden on a laptop so the table fits without scrolling sideways
      render: (_, r) => r.categories.map((c) => <Tag key={c}>{label(c)}</Tag>),
    },
    {
      title: "Connected",
      key: "connected_on",
      responsive: ["xxl"],
      sorter: true,
      dataIndex: "connected_on",
    },
    {
      title: "Last message",
      key: "last_message",
      sorter: true,
      render: (_, r) =>
        r.last_message_at ? (
          <Space direction="vertical" size={0}>
            <span>{showDate(r.last_message_at)}</span>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {r.messages_sent} sent · {r.messages_received} received
            </Typography.Text>
          </Space>
        ) : (
          <Typography.Text type="secondary">None</Typography.Text>
        ),
    },
  ];

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <PageHeader path="/connections" />
      <Card size="small">
        <Space wrap>
          <Input.Search
            allowClear
            placeholder="Name, company or position"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ width: narrow ? "100%" : 260 }}
          />
          {narrow && (
            <Button
              onClick={() => setShowFilters((v) => !v)}
              aria-expanded={showFilters}
            >
              Filters{" "}
              {extra > 0 && (
                <Badge count={extra} size="small" color="#1f5fbf" />
              )}
            </Button>
          )}
          {(!narrow || showFilters) && (
            <>
              <Select
                mode="multiple"
                allowClear
                showSearch
                placeholder="Country"
                aria-label="Country"
                style={{ minWidth: 200 }}
                value={query.country}
                loading={facets.isLoading}
                options={countryOptions}
                optionFilterProp="search"
                optionRender={(o) => (
                  <Space
                    style={{ width: "100%", justifyContent: "space-between" }}
                  >
                    <span>{o.label}</span>
                    {o.data.count > 0 && (
                      <Typography.Text type="secondary">
                        {o.data.count}
                      </Typography.Text>
                    )}
                  </Space>
                )}
                maxTagCount="responsive"
                onChange={(v: string[]) => {
                  // Keep only the chosen cities that are in the chosen countries.
                  const where = new Map((facets.data?.cities ?? []).map((c) => [c.name, c.country]));
                  const city = v.length ? (query.city ?? []).filter((c) => v.includes(where.get(c) ?? "")) : query.city;
                  update({ country: v, city });
                }}
              />
              <Select
                mode="multiple"
                allowClear
                showSearch
                placeholder="City"
                aria-label="City"
                style={{ minWidth: 180 }}
                value={query.city}
                loading={facets.isLoading}
                options={cityOptions}
                optionFilterProp="search"
                notFoundContent={query.country?.length ? "No cities known for these countries yet" : "No cities known yet"}
                optionRender={(o) => (
                  <Space style={{ width: "100%", justifyContent: "space-between" }}>
                    <span>
                      {o.label}
                      {!query.country?.length && o.data.country && (
                        <Typography.Text type="secondary"> · {o.data.country}</Typography.Text>
                      )}
                    </span>
                    <Typography.Text type="secondary">{o.data.count}</Typography.Text>
                  </Space>
                )}
                maxTagCount="responsive"
                onChange={(v: string[]) => update({ city: v })}
              />
              <Select
                mode="multiple"
                allowClear
                showSearch
                placeholder="Industry"
                aria-label="Industry"
                style={{ minWidth: 180 }}
                value={query.industry}
                loading={facets.isLoading}
                options={facets.data?.industries.map((i) => ({
                  value: i.key,
                  label: `${i.label} (${i.count})`,
                }))}
                optionFilterProp="label"
                maxTagCount="responsive"
                onChange={(v: string[]) => update({ industry: v })}
              />
              <Select
                mode="multiple"
                allowClear
                placeholder="Outreach"
                aria-label="Outreach status"
                style={{ minWidth: 180 }}
                value={query.outreach}
                options={facets.data?.outreach_statuses.map((o) => ({
                  value: o.key,
                  label: o.count ? `${o.label} (${o.count})` : o.label,
                }))}
                maxTagCount="responsive"
                onChange={(v: string[]) => update({ outreach: v })}
              />
              {!narrow && moreSet === 0 && (
                <Button type="text" onClick={() => setShowMore((v) => !v)} aria-expanded={moreOpen}>
                  {moreOpen ? "Fewer filters" : "More filters"}
                </Button>
              )}
              {moreOpen && (
                <>
              <DatePicker.RangePicker
                allowEmpty={[true, true]}
                placeholder={["Connected from", "to"]}
                aria-label="Connected between"
                value={[
                  query.connected_from ? dayjs(query.connected_from) : null,
                  query.connected_to ? dayjs(query.connected_to) : null,
                ]}
                onChange={(v) =>
                  update({
                    connected_from: v?.[0]
                      ? v[0].format("YYYY-MM-DD")
                      : undefined,
                    connected_to: v?.[1]
                      ? v[1].format("YYYY-MM-DD")
                      : undefined,
                  })
                }
              />
              <Select
                allowClear
                placeholder="Email"
                aria-label="Email"
                style={{ minWidth: 140 }}
                value={
                  query.has_email === undefined
                    ? undefined
                    : String(query.has_email)
                }
                options={[
                  { value: "true", label: "Has email" },
                  { value: "false", label: "No email" },
                ]}
                onChange={(v?: string) => update({ has_email: v })}
              />
              <Select
                mode="multiple"
                allowClear
                placeholder="Categories"
                style={{ minWidth: 200 }}
                value={query.categories}
                options={categories.data?.map((c) => ({
                  value: c.key,
                  label: c.label,
                }))}
                optionFilterProp="label"
                onChange={(v: string[]) => update({ categories: v })}
              />
              <Select
                mode="multiple"
                allowClear
                placeholder="Seniority"
                style={{ minWidth: 180 }}
                value={query.seniority}
                options={levels.data?.map((c) => ({
                  value: c.key,
                  label: c.label,
                }))}
                onChange={(v: string[]) => update({ seniority: v })}
              />
              <Select
                allowClear
                placeholder="Missing information"
                style={{ minWidth: 180 }}
                value={query.missing?.[0]}
                options={(Object.keys(FIELD_LABEL) as FieldName[]).map((f) => ({
                  value: f,
                  label: `No ${FIELD_LABEL[f].toLowerCase()}`,
                }))}
                onChange={(v?: string) =>
                  update({ missing: v ? [v] : undefined })
                }
              />
              <Select
                allowClear
                placeholder="In latest export"
                style={{ minWidth: 170 }}
                value={
                  query.in_latest_import === undefined
                    ? undefined
                    : String(query.in_latest_import)
                }
                options={[
                  { value: "true", label: "In latest export" },
                  { value: "false", label: "Not in latest export" },
                ]}
                onChange={(v?: string) => update({ in_latest_import: v })}
              />
              <Select
                allowClear
                placeholder="Messages"
                style={{ minWidth: 170 }}
                value={
                  query.replied
                    ? "replied"
                    : query.has_messages === undefined
                      ? undefined
                      : query.has_messages
                        ? "messaged"
                        : "never"
                }
                options={[
                  { value: "messaged", label: "Messaged" },
                  { value: "replied", label: "Replied to you" },
                  { value: "never", label: "Never messaged" },
                ]}
                onChange={(v?: string) =>
                  update({
                    has_messages:
                      v === "messaged"
                        ? "true"
                        : v === "never"
                          ? "false"
                          : undefined,
                    replied: v === "replied" ? "true" : undefined,
                  })
                }
              />
                </>
              )}
              {query.field && query.state && (
                <Tag
                  closable
                  onClose={() => update({ field: undefined, state: undefined })}
                  color={STATE_COLOR[query.state]}
                >
                  {FIELD_LABEL[query.field]}: {STATE_LABEL[query.state]}
                </Tag>
              )}
              {query.company_id && (
                <Tag closable onClose={() => update({ company_id: undefined })}>
                  One company
                </Tag>
              )}
            </>
          )}
          {filtered && (
            <Button
              type="link"
              onClick={() => {
                setSearch("");
                setParams(new URLSearchParams(), { replace: true });
              }}
            >
              Clear filters
            </Button>
          )}
        </Space>
      </Card>
      {contacts.isError && (
        <Alert
          type="error"
          showIcon
          message="The connections couldn't be loaded."
          description={contacts.error.message}
        />
      )}
      <Table
        rowKey="id"
        size="middle"
        loading={contacts.isFetching}
        dataSource={contacts.data?.items}
        columns={columns}
        scroll={{ x: wide ? 1180 : 900 }}
        sticky={{ getContainer: mainScroller }}
        locale={{ emptyText: "No connections match these filters." }}
        pagination={{
          current: query.page,
          pageSize: PAGE_SIZE,
          total: contacts.data?.total ?? 0,
          showSizeChanger: false,
          showTotal: (total) =>
            total === 1 ? "1 person" : `${total.toLocaleString()} people`,
        }}
        onChange={(pagination, _filters, sorter) => {
          const s = Array.isArray(sorter) ? sorter[0] : sorter;
          const key = s?.order ? String(s.columnKey) : undefined;
          update({
            page: String(pagination.current ?? 1),
            sort: key,
            order: key ? (s?.order === "descend" ? "desc" : "asc") : undefined,
          });
        }}
      />
    </Space>
  );
}
