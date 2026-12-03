import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Alert, Col, Input, Row, Segmented, Select, Table, Tag, Typography } from "antd";
import { useEffect, useState } from "react";

import { api } from "../../api/client";
import type { Category, Company, Job } from "../../api/types";
import { useDebounced } from "../../lib/useDebounced";

interface Props {
  job: Job;
  categories: Category[];
  onPickCompany: (name: string, categories: string[]) => void;
}

const SHORT_LEVEL: Record<string, string> = {
  executive: "VP/C-level",
  director: "head/director",
  senior: "senior",
  mid: "mid-level",
  entry: "entry",
  unknown: "no title",
};

export function CompaniesTab({ job, categories, onPickCompany }: Props) {
  const [only, setOnly] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<"size" | "name">("size");
  const [page, setPage] = useState(1);
  const q = useDebounced(search, 300);
  useEffect(() => setPage(1), [only, q, sort]);
  const categoryLabel = Object.fromEntries(categories.map((c) => [c.key, c.label]));

  const companies = useQuery({
    queryKey: ["companies", job.id, job.rules_version, only, q, sort, page],
    queryFn: () => api.companies(job.id, { categories: only, q, sort, page }),
    placeholderData: keepPreviousData,
  });

  return (
    <>
      <Row gutter={[12, 12]} style={{ marginBottom: 12 }}>
        <Col xs={24} md={10}>
          <label className="ciq-label">Only count people in</label>
          <Select
            mode="multiple"
            optionFilterProp="label"
            allowClear
            placeholder="All categories"
            style={{ width: "100%" }}
            value={only}
            options={categories.map((c) => ({ label: c.label, value: c.key }))}
            onChange={setOnly}
            aria-label="Only count people in"
          />
        </Col>
        <Col xs={24} md={9}>
          <label className="ciq-label">Company contains</label>
          <Input.Search allowClear maxLength={100} value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search companies" />
        </Col>
        <Col xs={24} md={5}>
          <label className="ciq-label">Sort</label>
          <Segmented
            block
            value={sort}
            onChange={(v) => setSort(v as "size" | "name")}
            options={[
              { label: "Most people", value: "size" },
              { label: "A to Z", value: "name" },
            ]}
          />
        </Col>
      </Row>
      {companies.isError && <Alert type="error" showIcon message={(companies.error as Error).message} />}
      <Table<Company>
        rowKey="key"
        size="middle"
        loading={companies.isFetching}
        dataSource={companies.data?.items ?? []}
        locale={{ emptyText: "No companies match." }}
        onRow={(c) => ({ onClick: () => onPickCompany(c.name, only), style: { cursor: "pointer" } })}
        pagination={{
          current: page,
          pageSize: 20,
          total: companies.data?.total ?? 0,
          onChange: setPage,
          showSizeChanger: false,
          showTotal: (n) => `${n.toLocaleString()} companies`,
        }}
        columns={[
          {
            title: "Company",
            dataIndex: "name",
            render: (name: string) => (
              <Typography.Link onClick={(e) => (e.stopPropagation(), onPickCompany(name, only))}>{name}</Typography.Link>
            ),
          },
          { title: "People", dataIndex: "count", width: 90, align: "right", render: (n: number) => n.toLocaleString() },
          {
            title: "Categories",
            dataIndex: "categories",
            render: (counts: Record<string, number>) => topEntries(counts, 4).map(([k, n]) => <Tag key={k}>{`${categoryLabel[k] ?? k}: ${n}`}</Tag>),
          },
          {
            title: "Seniority",
            dataIndex: "seniority",
            responsive: ["lg"],
            render: (counts: Record<string, number>) =>
              topEntries(counts, 3)
                .map(([k, n]) => `${n} ${SHORT_LEVEL[k] ?? k}`)
                .join(", "),
          },
        ]}
      />
      <Typography.Paragraph type="secondary" style={{ marginTop: 8 }}>
        Click a company to see its people in the Connections tab. Spellings are grouped ignoring case, punctuation and legal
        endings, so "Acme", "Acme Inc." and "ACME (Pvt) Ltd" count as one company.
      </Typography.Paragraph>
    </>
  );
}

function topEntries(counts: Record<string, number>, n: number): [string, number][] {
  return Object.entries(counts)
    .sort((a, b) => b[1] - a[1])
    .slice(0, n);
}
