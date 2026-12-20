import { ArrowLeftOutlined, EditOutlined, LinkOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Card, Col, Descriptions, Empty, Form, Input, List, Modal, Popconfirm, Row, Skeleton, Space, Table, Tag, Timeline, Tooltip, Typography } from "antd";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ActivitiesCard } from "../activity/ActivitiesCard";
import { ApiError, api } from "../../api/client";
import { ConversationsCard } from "../archive/ConversationsCard";
import { ContactCareerCard } from "../career/ContactCareerCard";
import { ContactOutreachCard } from "../outreach/ContactOutreachCard";
import { ContactProfileLookup } from "../priorities/ProfileLookup";
import { ScoresCard } from "../priorities/ScoresCard";
import type { Candidate, ContactDetail, ContactField, FieldName } from "../../api/types";
import { FIELD_LABEL, STATE_COLOR, STATE_HELP, STATE_LABEL, sourceLabel } from "../../lib/provenance";
import { SectionTitle } from "../../components/PageHeader";

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString() : "");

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

export function ContactDetailPage() {
  const { id = "" } = useParams();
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
        action={<Link to="/connections">Back to connections</Link>}
      />
    );
  const c = contact.data;
  const label = (key: string) => categories.data?.find((x) => x.key === key)?.label ?? key;
  const level = levels.data?.find((x) => x.key === c.seniority)?.label ?? c.seniority;
  const saved = c.saved;

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Link to="/connections">
        <ArrowLeftOutlined /> Connections
      </Link>
      <Card>
        <Space direction="vertical" size={4}>
          <Typography.Title level={3} style={{ margin: 0 }}>
            {c.full_name ?? "(no name yet)"}
          </Typography.Title>
          <Space wrap>
            {c.categories.map((k) => (
              <Tag key={k}>{label(k)}</Tag>
            ))}
            <Tag color="purple">{level}</Tag>
            {c.company && <Link to={`/companies/${c.company.id}`}>{c.company.name}</Link>}
            {c.profile_url && (
              <a href={c.profile_url} target="_blank" rel="noreferrer noopener">
                <LinkOutlined /> LinkedIn profile
              </a>
            )}
            <ContactProfileLookup contactId={c.id} hasProfile={!!c.profile_url} />
          </Space>
          <Typography.Text type="secondary">
            Connected {c.connected_on ?? "date unknown"} · {c.in_latest_import ? "in your latest export" : "not in your latest export"}
          </Typography.Text>
        </Space>
      </Card>

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={14}>
          <Space direction="vertical" style={{ width: "100%" }}>
            <Typography.Title level={5} style={{ margin: 0 }}>
              Profile, with where each value comes from
            </Typography.Title>
            {c.fields.map((f) => (
              <FieldCard key={f.field} contact={c} f={f} />
            ))}
          </Space>
        </Col>
        <Col xs={24} xl={10}>
          <Space direction="vertical" style={{ width: "100%" }}>
            <ContactOutreachCard contactId={c.id} name={c.full_name} />
            <ActivitiesCard contact={{ id: c.id, name: c.full_name ?? "(no name)" }} />
            <ScoresCard contactId={c.id} />
            <ContactCareerCard contactId={c.id} />
            <ConversationsCard contactId={c.id} />
            <Card size="small" className="section" title={<SectionTitle title={"Saved details and contact history"} description="Your notes and follow-up date, and every time you were in touch." />}>
              {saved.saved ? (
                <Descriptions size="small" column={1}>
                  <Descriptions.Item label="Status">{saved.status.replace(/_/g, " ")}</Descriptions.Item>
                  <Descriptions.Item label="Score">{saved.score ?? "-"}</Descriptions.Item>
                  <Descriptions.Item label="Tags">{saved.tags.length ? saved.tags.map((t) => <Tag key={t}>{t}</Tag>) : "-"}</Descriptions.Item>
                  <Descriptions.Item label="Next follow-up">{saved.next_follow_up ?? "-"}</Descriptions.Item>
                  <Descriptions.Item label="Last contacted">{saved.last_contacted_on ?? "-"}</Descriptions.Item>
                  <Descriptions.Item label="Notes">{saved.notes ?? "-"}</Descriptions.Item>
                </Descriptions>
              ) : (
                <Typography.Text type="secondary">Nothing saved yet.</Typography.Text>
              )}
              {saved.events.length > 0 && (
                <Timeline
                  style={{ marginTop: 16 }}
                  items={saved.events.map((e) => ({
                    children: `${e.occurred_on} · ${e.direction === "outbound" ? "You contacted them" : "They replied"} · ${e.channel}${e.summary ? ` · ${e.summary}` : ""}`,
                  }))}
                />
              )}
            </Card>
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
                            {new Date(a.created_at).toLocaleString()} · {a.actor === "system" ? "ConnectIQ" : "you"}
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
          </Space>
        </Col>
      </Row>
    </Space>
  );
}
