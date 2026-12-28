import { ArrowLeftOutlined, EditOutlined, EnvironmentOutlined, LinkOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Card, Col, Empty, Form, Input, List, Modal, Popconfirm, Row, Skeleton, Space, Table, Tabs, Tag, Timeline, Tooltip, Typography } from "antd";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { ActivitiesCard } from "../activity/ActivitiesCard";
import { ApiError, api } from "../../api/client";
import { ConversationsCard } from "../archive/ConversationsCard";
import { ContactCareerCard } from "../career/ContactCareerCard";
import { ContactOutreachCard } from "../outreach/ContactOutreachCard";
import { ContactResearch } from "../founders/ContactResearch";
import { StartOutreachButton } from "../outreach/StartOutreachButton";
import { ContactProfileLookup } from "../priorities/ProfileLookup";
import { ScoresCard } from "../priorities/ScoresCard";
import type { Candidate, ContactDetail, ContactField, FieldName } from "../../api/types";
import { FIELD_LABEL, STATE_COLOR, STATE_HELP, STATE_LABEL, sourceLabel } from "../../lib/provenance";
import { SectionTitle } from "../../components/PageHeader";
import { showDate, showDateTime } from "../../lib/dates";

const when = (iso: string | null) => (iso ? showDate(iso) : "");

function CandidateLine({ c, onUse, busy }: { c: Candidate; onUse?: () => void; busy?: boolean }) {
  return (
    <Space wrap size={4}>
      <Typography.Text delete={!c.current} type={c.current ? undefined : "secondary"}>
        {c.value ?? "Not known"}
      </Typography.Text>
      <Tag>{sourceLabel(c.source)}</Tag>
      <Typography.Text type="secondary">{c.status.replace("_", " ")}</Typography.Text>
      {c.observed_at && <Typography.Text type="secondary">{when(c.observed_at)}</Typography.Text>}
      {c.confidence && <Typography.Text type="secondary">confidence {c.confidence}</Typography.Text>}
      {c.evidence_url && (
        <a href={c.evidence_url} target="_blank" rel="noreferrer noopener">
          <LinkOutlined /> source
        </a>
      )}
      {c.note && <Typography.Text type="secondary">“{c.note}”</Typography.Text>}
      {c.winner && <Tag color="blue">shown</Tag>}
      {!c.current && <Typography.Text type="secondary">(replaced)</Typography.Text>}
      {onUse && c.value && (
        <Button size="small" onClick={onUse} loading={busy}>
          Use this
        </Button>
      )}
    </Space>
  );
}

function FieldCard({ contact, f }: { contact: ContactDetail; f: ContactField }) {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [editing, setEditing] = useState(false);
  const [form] = Form.useForm<{ value?: string; note?: string; source_url?: string }>();
  const refresh = (data?: ContactDetail) => {
    if (data) queryClient.setQueryData(["contact", contact.id], data);
    else void queryClient.invalidateQueries({ queryKey: ["contact", contact.id] });
    void queryClient.invalidateQueries({ queryKey: ["contacts"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };
  const save = useMutation({
    mutationFn: (body: { value: string | null; note?: string | null; source_url?: string | null }) => api.addFact(contact.id, { field: f.field, ...body }),
    onSuccess: (data) => {
      refresh(data);
      setEditing(false);
      message.success(`${FIELD_LABEL[f.field]} saved as verified by you.`);
    },
    onError: (e) => message.error(e instanceof ApiError ? e.message : "That couldn't be saved."),
  });
  const undo = useMutation({
    mutationFn: () => api.undoField(contact.id, f.field),
    onSuccess: () => {
      refresh();
      message.success("Your value was withdrawn; the next source is shown.");
    },
  });
  const yours = f.candidates.some((c) => c.source === "manual" && c.current);
  const history = f.candidates.filter((c) => !c.winner);

  return (
    <Card
      size="small"
      title={FIELD_LABEL[f.field]}
      extra={
        <Space>
          {yours && (
            <Popconfirm title="Withdraw your value for this field?" onConfirm={() => undo.mutate()}>
              <Button size="small" loading={undo.isPending}>
                Undo my value
              </Button>
            </Popconfirm>
          )}
          <Button
            size="small"
            icon={<EditOutlined />}
            onClick={() => {
              form.setFieldsValue({ value: f.value ?? "", note: "", source_url: "" });
              setEditing(true);
            }}
          >
            Set
          </Button>
        </Space>
      }
    >
      <Space direction="vertical" style={{ width: "100%" }}>
        <Space wrap>
          <Typography.Text strong style={{ fontSize: 16 }}>
            {f.value ?? <Typography.Text type="secondary">Unknown</Typography.Text>}
          </Typography.Text>
          <Tooltip title={STATE_HELP[f.state]}>
            <Tag color={STATE_COLOR[f.state]}>{STATE_LABEL[f.state]}</Tag>
          </Tooltip>
          {f.source && <Typography.Text type="secondary">from {sourceLabel(f.source)}</Typography.Text>}
          {f.value && f.state !== "manually_verified" && (
            <Button size="small" type="link" onClick={() => save.mutate({ value: f.value, note: "Confirmed" })} loading={save.isPending}>
              Confirm
            </Button>
          )}
        </Space>
        {f.conflicts.length > 0 && (
          <Alert
            type="warning"
            showIcon
            message="A newer source disagrees. Nothing was changed; choose the right value."
            description={
              <Space direction="vertical">
                {f.conflicts.map((c, i) => (
                  <CandidateLine key={i} c={c} busy={save.isPending} onUse={() => save.mutate({ value: c.value, note: `Chose the value from ${sourceLabel(c.source)}` })} />
                ))}
              </Space>
            }
          />
        )}
        {history.length > 0 && (
          <details>
            <summary style={{ cursor: "pointer", color: "#666" }}>Other values and history ({history.length})</summary>
            <List size="small" dataSource={history} renderItem={(c) => <List.Item><CandidateLine c={c} /></List.Item>} />
          </details>
        )}
      </Space>
      <Modal
        open={editing}
        title={`Set ${FIELD_LABEL[f.field].toLowerCase()}`}
        okText="Save as verified by me"
        confirmLoading={save.isPending}
        onCancel={() => setEditing(false)}
        onOk={() => form.submit()}
      >
        <Form
          form={form}
          layout="vertical"
          onFinish={(v) => save.mutate({ value: v.value?.trim() || null, note: v.note?.trim() || null, source_url: v.source_url?.trim() || null })}
        >
          <button type="submit" hidden aria-hidden="true" />
          <Form.Item name="value" label="Value" extra="Leave empty to record that you checked and it isn't known.">
            <Input maxLength={300} />
          </Form.Item>
          <Form.Item name="note" label="Note (optional)">
            <Input maxLength={1000} placeholder="How you know, e.g. 'from their profile, 19 Dec'" />
          </Form.Item>
          <Form.Item
            name="source_url"
            label="Source link (optional)"
            rules={[{ pattern: /^https?:\/\//i, message: "A web address starting with http:// or https://" }]}
          >
            <Input maxLength={2000} placeholder="https://" />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  );
}

const AUDIT_LABEL: Record<string, string> = {
  "fact.created": "Value recorded",
  "fact.withdrawn": "Value withdrawn",
  "contact.created": "Contact created",
};

const TABS = ["overview", "conversations", "research", "opportunities", "history"] as const;
type Tab = (typeof TABS)[number];

/** One person: who they are and how each fact is known, then their conversations, opportunities and history. */
export function ContactDetailPage() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const contact = useQuery({ queryKey: ["contact", id], queryFn: () => api.contact(id), enabled: !!id });
  const categories = useQuery({ queryKey: ["categories"], queryFn: api.categories, staleTime: Infinity });
  const levels = useQuery({ queryKey: ["seniority-levels"], queryFn: api.seniorityLevels, staleTime: Infinity });

  if (contact.isPending) return <Skeleton active />;
  if (contact.isError)
    return (
      <Alert
        type={contact.error instanceof ApiError && contact.error.status === 404 ? "warning" : "error"}
        showIcon
        message={contact.error instanceof ApiError && contact.error.status === 404 ? "This contact doesn't exist." : "The contact couldn't be loaded."}
        action={<Link to="/connections">Back to People</Link>}
      />
    );
  const c = contact.data;
  const label = (key: string) => categories.data?.find((x) => x.key === key)?.label ?? key;
  const level = levels.data?.find((x) => x.key === c.seniority)?.label ?? c.seniority;
  const saved = c.saved;
  const fact = (name: FieldName) => c.fields.find((f) => f.field === name);
  const position = fact("position")?.value;
  const country = fact("country");
  const place = [fact("city")?.value, country?.value].filter(Boolean).join(", ");
  const tab = TABS.some((t) => t === params.get("tab")) ? (params.get("tab") as Tab) : "overview";
  const openTab = (key: string) => {
    const next = new URLSearchParams(params);
    if (key === "overview") next.delete("tab");
    else next.set("tab", key);
    setParams(next, { replace: true });
  };

  return (
    <div className="page-stack">
      <Card className="person-header">
        <div className="person-header-row">
          <div className="person-header-text">
            <Link to="/connections" className="page-back">
              <ArrowLeftOutlined /> People
            </Link>
            <h1 className="page-title">{c.full_name ?? "(no name yet)"}</h1>
            <div className="person-role">
              {position ?? <Typography.Text type="secondary">Position unknown</Typography.Text>}
              {c.company && (
                <>
                  {" · "}
                  <Link to={`/companies/${c.company.id}`}>{c.company.name}</Link>
                </>
              )}
            </div>
            <div className="person-meta">
              <span>
                <EnvironmentOutlined /> {place || "Location unknown"}
                {country?.value && (
                  <Tooltip title={STATE_HELP[country.state]}>
                    <Tag color={STATE_COLOR[country.state]} className="person-state">
                      {STATE_LABEL[country.state]}
                    </Tag>
                  </Tooltip>
                )}
              </span>
              <span>Connected {showDate(c.connected_on) || "date unknown"}</span>
              <span>{c.in_latest_import ? "In your latest export" : "Not in your latest export"}</span>
            </div>
            <Space wrap size={[8, 8]} className="person-tags">
              {c.categories.map((k) => (
                <Tag key={k}>{label(k)}</Tag>
              ))}
              <Tag>{level}</Tag>
              {c.profile_url && (
                <a href={c.profile_url} target="_blank" rel="noreferrer noopener">
                  <LinkOutlined /> LinkedIn profile
                </a>
              )}
              <ContactProfileLookup contactId={c.id} hasProfile={!!c.profile_url} />
            </Space>
          </div>
          <div className="page-actions">
            <StartOutreachButton contactId={c.id} name={c.full_name} type="primary" />
          </div>
        </div>
      </Card>

      <Tabs
        className="page-tabs"
        activeKey={tab}
        onChange={openTab}
        items={[
          {
            key: "overview",
            label: "Overview",
            children: (
              <Row gutter={[16, 16]}>
                <Col xs={24} xl={14}>
                  <Space direction="vertical" style={{ width: "100%" }}>
                    <SectionTitle title="Profile" description="What's known about them, and where each value comes from." />
                    {c.fields.map((f) => (
                      <FieldCard key={f.field} contact={c} f={f} />
                    ))}
                  </Space>
                </Col>
                <Col xs={24} xl={10}>
                  <Space direction="vertical" style={{ width: "100%" }}>
                    <ScoresCard contactId={c.id} />
                    <ActivitiesCard contact={{ id: c.id, name: c.full_name ?? "(no name)" }} />
                  </Space>
                </Col>
              </Row>
            ),
          },
          {
            key: "conversations",
            label: "Conversations",
            children: (
              <Row gutter={[16, 16]}>
                <Col xs={24} xl={12}>
                  <ContactOutreachCard contactId={c.id} name={c.full_name} />
                </Col>
                <Col xs={24} xl={12}>
                  <ConversationsCard contactId={c.id} />
                </Col>
              </Row>
            ),
          },
          { key: "research", label: "Research", children: <ContactResearch contactId={c.id} /> },
          { key: "opportunities", label: "Opportunities and saved", children: <ContactCareerCard contactId={c.id} /> },
          {
            key: "history",
            label: "History",
            children: (
              <Row gutter={[16, 16]}>
                <Col xs={24} xl={12}>
      <Card size="small" className="section" title={<SectionTitle title={"Change history"} description="Every change to this person's facts, and where it came from." />}>
            {c.audit.length ? (
              <Timeline
                items={c.audit.map((a) => {
                  const ch = a.changes as { field?: FieldName; value?: string | null; source?: string };
                  return {
                    children: (
                      <Space direction="vertical" size={0}>
                        <span>
                          {AUDIT_LABEL[a.action] ?? a.action}
                          {ch.field ? `: ${FIELD_LABEL[ch.field] ?? ch.field}` : ""}
                          {ch.value !== undefined ? ` = ${ch.value ?? "not known"}` : ""}
                        </span>
                        <Typography.Text type="secondary">
                          {showDateTime(a.created_at)} · {a.actor === "system" ? "ConnectIQ" : "you"}
                          {ch.source ? ` · ${sourceLabel(ch.source)}` : ""}
                        </Typography.Text>
                      </Space>
                    ),
                  };
                })}
              />
            ) : (
              <Typography.Text type="secondary">No changes recorded yet.</Typography.Text>
            )}
          </Card>
                </Col>
                <Col xs={24} xl={12}>
                  <Space direction="vertical" style={{ width: "100%" }}>
      <Card size="small" className="section" title={<SectionTitle title={`Imports (${c.imports.length})`} description="The LinkedIn files this person appeared in." />}>
              {c.imports.length ? (
                <Table
                  size="small"
                  rowKey="connection_id"
                  pagination={false}
                  dataSource={c.imports}
                  scroll={{ x: true }}
                  columns={[
                    { title: "File", render: (_, r) => <Space direction="vertical" size={0}><span>{r.source_filename ?? "Connections file"}</span><Typography.Text type="secondary">{when(r.uploaded_at)}</Typography.Text></Space> },
                    { title: "Position", dataIndex: "position" },
                    { title: "Company", dataIndex: "company" },
                    { title: "", render: (_, r) => (r.latest ? <Tag color="blue">newest</Tag> : null) },
                  ]}
                />
              ) : (
                <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No import contains this person any more. The values above are the last known ones." />
              )}
            </Card>
                    {saved.notes && (
                      <Card size="small" className="section" title={<SectionTitle title="Notes from before Outreach" description="Saved on this person before conversations were tracked in Outreach." />}>
                        <Typography.Paragraph style={{ marginBottom: 0, whiteSpace: "pre-wrap" }}>{saved.notes}</Typography.Paragraph>
                      </Card>
                    )}
                  </Space>
                </Col>
              </Row>
            ),
          },
        ]}
      />
    </div>
  );
}
