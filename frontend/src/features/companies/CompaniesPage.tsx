import { ArrowLeftOutlined, ExperimentOutlined, LinkOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Card, Descriptions, Drawer, Input, Skeleton, Space, Table, Tag, Tooltip, Typography } from "antd";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ApiError, api } from "../../api/client";
import { ActivitiesCard } from "../activity/ActivitiesCard";
import type { CompanyField, CompanyRow, FieldState } from "../../api/types";
import { STATE_COLOR, STATE_HELP, STATE_LABEL } from "../../lib/provenance";
import { useDebounced } from "../../lib/useDebounced";
import { CompanyFieldsCard } from "./CompanyFieldsCard";
import { ResearchPanel } from "./ResearchPanel";
import { count } from "../../lib/plural";
import { PageHeader, SectionTitle } from "../../components/PageHeader";
import { showDate } from "../../lib/dates";

const unknown = <Typography.Text type="secondary">Unknown</Typography.Text>;

function Valued({ row, field }: { row: CompanyRow; field: CompanyField }) {
  const value = row[field as "industry" | "hq_country"];
  if (!value) return unknown;
  const state = (row.field_status[field] ?? "unknown") as FieldState;
  return (
    <Space size={4} wrap>
      <span>{value}</span>
      {state !== "manually_verified" && (
        <Tooltip title={STATE_HELP[state]}>
          <Tag color={STATE_COLOR[state]} style={{ marginInlineEnd: 0 }}>
            {STATE_LABEL[state]}
          </Tag>
        </Tooltip>
      )}
    </Space>
  );
}

export function CompaniesPage() {
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState<{ sort: "name" | "contacts"; order: "asc" | "desc" }>({ sort: "contacts", order: "desc" });
  const query = useDebounced(q, 300);
  const [researching, setResearching] = useState(false);
  const companies = useQuery({
    queryKey: ["company-list", query, page, sort],
    queryFn: () => api.companyList({ q: query, page, ...sort }),
    placeholderData: (prev) => prev,
  });

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <PageHeader
        path="/companies"
        extra={
          <Button icon={<ExperimentOutlined />} onClick={() => setResearching(true)}>
            Research companies
          </Button>
        }
      />
      <Drawer title="Research companies" open={researching} onClose={() => setResearching(false)} width={720} destroyOnClose>
        <ResearchPanel />
      </Drawer>
      <Input.Search
        allowClear
        placeholder="Company name"
        style={{ maxWidth: 320 }}
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setPage(1);
        }}
      />
      {companies.isError && <Alert type="error" showIcon message="The companies couldn't be loaded." description={companies.error.message} />}
      <Table<CompanyRow>
        rowKey="id"
        loading={companies.isFetching}
        dataSource={companies.data?.items}
        scroll={{ x: 700 }}
        locale={{ emptyText: "No companies match." }}
        pagination={{ current: page, pageSize: 50, total: companies.data?.total ?? 0, showSizeChanger: false, showTotal: (t) => count(t, "company", "companies") }}
        onChange={(p, _f, sorter) => {
          const s = Array.isArray(sorter) ? sorter[0] : sorter;
          setPage(p.current ?? 1);
          if (s?.order) setSort({ sort: s.columnKey === "name" ? "name" : "contacts", order: s.order === "ascend" ? "asc" : "desc" });
        }}
        columns={[
          {
            title: "Company",
            key: "name",
            sorter: true,
            sortOrder: sort.sort === "name" ? (sort.order === "asc" ? "ascend" : "descend") : null,
            render: (_, r) => <Link to={`/companies/${r.id}`}>{r.name}</Link>,
          },
          {
            title: "Your connections",
            key: "contacts",
            dataIndex: "contacts",
            align: "right",
            sorter: true,
            sortOrder: sort.sort === "contacts" ? (sort.order === "asc" ? "ascend" : "descend") : null,
          },
          { title: "Headquarters", key: "hq", render: (_, r) => <Valued row={r} field="hq_country" /> },
          { title: "Industry", key: "industry", render: (_, r) => <Valued row={r} field="industry" /> },
        ]}
      />
    </Space>
  );
}

export function CompanyDetailPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const company = useQuery({ queryKey: ["company", id], queryFn: () => api.company(id), enabled: !!id });
  const people = useQuery({
    queryKey: ["contacts", { company_id: id }],
    queryFn: () => api.contacts({ company_id: id, page_size: 200, sort: "name" }),
    enabled: !!id,
  });

  if (company.isPending) return <Skeleton active />;
  if (company.isError)
    return (
      <Alert
        type={company.error instanceof ApiError && company.error.status === 404 ? "warning" : "error"}
        showIcon
        message={company.error instanceof ApiError && company.error.status === 404 ? "This company doesn't exist." : "The company couldn't be loaded."}
        action={<Link to="/companies">Back to companies</Link>}
      />
    );
  const c = company.data;
  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Link to="/companies">
        <ArrowLeftOutlined /> Companies
      </Link>
      <Card>
        <Typography.Title level={3} style={{ marginTop: 0 }}>
          {c.name}
        </Typography.Title>
        <Descriptions size="small" column={{ xs: 1, md: 2 }}>
          <Descriptions.Item label="Your connections">{c.contacts}</Descriptions.Item>
          <Descriptions.Item label="Spellings in your exports">
            {c.spellings.map((s) => (
              <Tag key={s}>{s}</Tag>
            ))}
          </Descriptions.Item>
          <Descriptions.Item label="Careers page">
            {c.careers_url ? (
              <a href={c.careers_url} target="_blank" rel="noreferrer noopener">
                <LinkOutlined /> {c.careers_url}
              </a>
            ) : (
              unknown
            )}
          </Descriptions.Item>
          <Descriptions.Item label="Researched">{c.researched_at ? showDate(c.researched_at) : "Not yet"}</Descriptions.Item>
          <Descriptions.Item label="Last verified">{c.last_verified_at ? showDate(c.last_verified_at) : "Never"}</Descriptions.Item>
        </Descriptions>
      </Card>
      <CompanyFieldsCard companyId={c.id} />
      <ActivitiesCard company={{ id: c.id, name: c.name }} />
      <Card className="section" title={<SectionTitle title={"People you know here"} description="Your connections who work at this company." />} size="small">
        <Table
          rowKey="id"
          size="small"
          loading={people.isFetching}
          dataSource={people.data?.items}
          pagination={false}
          scroll={{ x: 600 }}
          onRow={(r) => ({ onClick: () => navigate(`/connections/${r.id}`), style: { cursor: "pointer" } })}
          columns={[
            { title: "Name", render: (_, r) => <Link to={`/connections/${r.id}`}>{r.full_name ?? "(no name yet)"}</Link> },
            { title: "Position", dataIndex: "position" },
            { title: "Country", render: (_, r) => r.country ?? unknown },
          ]}
        />
      </Card>
    </Space>
  );
}
