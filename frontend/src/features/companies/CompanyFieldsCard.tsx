import { EditOutlined, LinkOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Card, Form, Input, List, Modal, Popconfirm, Select, Space, Tag, Tooltip, Typography } from "antd";
import { useState } from "react";

import { ApiError, api } from "../../api/client";
import type { CompanyFact, CompanyField, FieldState } from "../../api/types";
import { STATE_COLOR, STATE_HELP, STATE_LABEL, sourceLabel } from "../../lib/provenance";
import { SectionTitle } from "../../components/PageHeader";
import { showDate } from "../../lib/dates";

const FIELDS: { key: CompanyField; label: string }[] = [
  { key: "industry", label: "Industry" },
  { key: "hq_country", label: "Headquarters country" },
  { key: "website", label: "Website" },
  { key: "size_band", label: "Employees" },
  { key: "description", label: "Description" },
];

function FactLine({ f }: { f: CompanyFact }) {
  return (
    <Space direction="vertical" size={0}>
      <Space wrap size={4}>
        <Typography.Text>{f.value ?? "Not known"}</Typography.Text>
        <Typography.Text type="secondary">
          · {sourceLabel(f.source)}, {showDate(f.observed_at)}
          {f.current ? "" : " (replaced)"}
        </Typography.Text>
      </Space>
      {f.note && <Typography.Text type="secondary">{f.note}</Typography.Text>}
      {f.evidence_url && (
        <a href={f.evidence_url} target="_blank" rel="noreferrer noopener">
          <LinkOutlined /> {f.evidence_url}
        </a>
      )}
      {f.evidence_excerpt && f.evidence_url && <Typography.Text type="secondary">"{f.evidence_excerpt}"</Typography.Text>}
    </Space>
  );
}

/** A company's researched details, where each came from, and your confirmations and corrections. */
export function CompanyFieldsCard({ companyId }: { companyId: string }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [editing, setEditing] = useState<CompanyField | null>(null);
  const [form] = Form.useForm<{ value?: string; note?: string; source_url?: string }>();
  const facts = useQuery({ queryKey: ["company-facts", companyId], queryFn: () => api.companyFacts(companyId) });
  const options = useQuery({ queryKey: ["enrichment-options"], queryFn: api.enrichmentOptions, staleTime: Infinity });

  const done = () => {
    qc.invalidateQueries({ queryKey: ["company-facts", companyId] });
    qc.invalidateQueries({ queryKey: ["company", companyId] });
    qc.invalidateQueries({ queryKey: ["company-list"] });
  };
  const save = useMutation({
    mutationFn: (body: { field: CompanyField; value: string | null; note?: string; source_url?: string }) => api.addCompanyFact(companyId, body),
    onSuccess: () => {
      done();
      setEditing(null);
      message.success("Saved as confirmed by you.");
    },
    onError: (e) => message.error(e instanceof ApiError ? e.message : "That couldn't be saved."),
  });
  const withdraw = useMutation({
    mutationFn: (field: CompanyField) => api.withdrawCompanyFact(companyId, field),
    onSuccess: () => {
      done();
      message.success("Your value was withdrawn; the next source shows.");
    },
  });

  const data = facts.data;
  const pick = (field: CompanyField) => {
    if (field === "industry") return options.data?.industries;
    if (field === "hq_country") return options.data?.countries;
    if (field === "size_band") return options.data?.size_bands;
    return undefined;
  };
  const editingLabel = FIELDS.find((f) => f.key === editing)?.label ?? "";

  return (
    <Card size="small" className="section" title={<SectionTitle title={"Company details"} description="Industry, size and headquarters, each with where it came from." />} loading={facts.isPending}>
      {data && (
        <List
          dataSource={FIELDS}
          renderItem={({ key, label }) => {
            const state = (data.field_status[key] ?? "unknown") as FieldState;
            const value = data.values[key];
            const history = data.facts.filter((f) => f.field === key);
            const current = history.find((f) => f.current && f.value === value) ?? history.find((f) => f.current);
            const yours = history.some((f) => f.current && f.source === "manual");
            return (
              <List.Item
                actions={[
                  value && state !== "manually_verified" ? (
                    <Button key="ok" size="small" type="link" loading={save.isPending} onClick={() => save.mutate({ field: key, value, note: "Confirmed" })}>
                      Confirm
                    </Button>
                  ) : null,
                  yours ? (
                    <Popconfirm key="undo" title="Withdraw your value?" onConfirm={() => withdraw.mutate(key)}>
                      <Button size="small" type="link">
                        Undo mine
                      </Button>
                    </Popconfirm>
                  ) : null,
                  <Button
                    key="set"
                    size="small"
                    icon={<EditOutlined />}
                    onClick={() => {
                      form.setFieldsValue({ value: value ?? undefined, note: "", source_url: "" });
                      setEditing(key);
                    }}
                  >
                    Set
                  </Button>,
                ].filter(Boolean)}
              >
                <List.Item.Meta
                  title={
                    <Space wrap size={8}>
                      <Typography.Text type="secondary" style={{ minWidth: 160, display: "inline-block" }}>
                        {label}
                      </Typography.Text>
                      {key === "website" && value ? (
                        <a href={`https://${value}`} target="_blank" rel="noreferrer noopener">
                          {value}
                        </a>
                      ) : (
                        <Typography.Text strong={!!value}>{value ?? "Unknown"}</Typography.Text>
                      )}
                      {value && (
                        <Tooltip title={STATE_HELP[state]}>
                          <Tag color={STATE_COLOR[state]}>{STATE_LABEL[state]}</Tag>
                        </Tooltip>
                      )}
                      {current && value && <Typography.Text type="secondary">from {sourceLabel(current.source)}</Typography.Text>}
                    </Space>
                  }
                  description={
                    history.length > 0 ? (
                      <details>
                        <summary style={{ cursor: "pointer" }}>Sources ({history.length})</summary>
                        <List size="small" dataSource={history} renderItem={(f) => <List.Item><FactLine f={f} /></List.Item>} />
                      </details>
                    ) : null
                  }
                />
              </List.Item>
            );
          }}
        />
      )}
      <Modal
        open={editing !== null}
        title={`Set ${editingLabel.toLowerCase()}`}
        okText="Save as confirmed by me"
        confirmLoading={save.isPending}
        onCancel={() => setEditing(null)}
        onOk={() => form.submit()}
        destroyOnClose
      >
        <Form
          form={form}
          layout="vertical"
          onFinish={(v) => editing && save.mutate({ field: editing, value: v.value?.trim() || null, note: v.note || undefined, source_url: v.source_url || undefined })}
        >
          <Form.Item name="value" label={editingLabel} extra="Leave empty to record that you checked and it isn't known.">
            {editing && pick(editing) ? (
              <Select allowClear showSearch options={pick(editing)!.map((o) => ({ value: o, label: o }))} />
            ) : editing === "description" ? (
              <Input.TextArea rows={3} maxLength={600} />
            ) : (
              <Input maxLength={600} placeholder={editing === "website" ? "example.com" : undefined} />
            )}
          </Form.Item>
          <Form.Item name="source_url" label="Where you saw it (optional)" rules={[{ pattern: /^https?:\/\//i, message: "Links start with https://" }]}>
            <Input placeholder="https://" />
          </Form.Item>
          <Form.Item name="note" label="Note (optional)">
            <Input maxLength={2000} />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  );
}
