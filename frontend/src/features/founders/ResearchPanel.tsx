import { DeleteOutlined, EditOutlined, LinkOutlined, PlusOutlined } from "@ant-design/icons";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Card, DatePicker, Empty, Form, Input, Modal, Popconfirm, Segmented, Select, Space, Tag } from "antd";
import dayjs from "dayjs";
import type { Dayjs } from "dayjs";
import { useState } from "react";

import { api } from "../../api/client";
import { SectionTitle } from "../../components/PageHeader";
import { showDate } from "../../lib/dates";
import { WHO, choices, day, errorText, labelOf, tidy, useFounderChange } from "./shared";
import type { PanelProps } from "./shared";
import type { Finding, FindingInput } from "./types";

type Values = Omit<FindingInput, "happened_on"> & { happened_on?: Dayjs | null };

const CONFIDENCE = [
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
];

function FindingModal({ f, o, editing, onClose }: PanelProps & { editing: Finding | "new" | null; onClose: () => void }) {
  const [form] = Form.useForm<Values>();
  const old = editing && editing !== "new" ? editing : null;
  const save = useFounderChange((v: FindingInput) => (old ? api.replaceFinding(f.id, old.id, v) : api.addFinding(f.id, v)), "Finding saved.", onClose);
  const own = Form.useWatch("source_type", form) === "own_knowledge";
  const fact = Form.useWatch("kind", form) !== "inference";
  return (
    <Modal
      open={!!editing}
      title={old ? "Correct this finding" : "Add a finding"}
      okText="Save"
      onCancel={onClose}
      onOk={() => form.submit()}
      confirmLoading={save.isPending}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        preserve={false}
        initialValues={
          old
            ? { ...old, happened_on: old.happened_on ? dayjs(old.happened_on) : null }
            : { kind: "fact", confidence: "high", topic: "company", source_type: "website" }
        }
        onFinish={(v) => save.mutate(tidy({ ...v, happened_on: day(v.happened_on) }))}
      >
        <Form.Item name="topic" label="About" rules={[{ required: true }]}>
          <Select showSearch optionFilterProp="label" options={choices(o?.topics)} />
        </Form.Item>
        <Form.Item name="statement" label="What you found" rules={[{ required: true, min: 3, whitespace: true, message: "Write what you found." }]}>
          <Input.TextArea rows={3} maxLength={1000} />
        </Form.Item>
        <Form.Item name="kind" label="Is it a fact?" extra="A fact is something a page says. Your own conclusion is an inference.">
          <Segmented
            options={[
              { value: "fact", label: "Fact" },
              { value: "inference", label: "Inference" },
            ]}
          />
        </Form.Item>
        <Form.Item name="source_type" label="Where from">
          <Select allowClear options={choices(o?.source_types)} />
        </Form.Item>
        <Form.Item name="source_url" label="Link to the page" rules={[{ required: fact && !own, message: "A fact needs the page it comes from." }]}>
          <Input maxLength={2000} placeholder="https://" />
        </Form.Item>
        <Form.Item name="excerpt" label="The words that prove it (optional)">
          <Input.TextArea rows={2} maxLength={600} />
        </Form.Item>
        <Space size="large" wrap>
          <Form.Item name="happened_on" label="When it happened (optional)">
            <DatePicker format="D MMM YYYY" />
          </Form.Item>
          <Form.Item name="confidence" label="How sure">
            <Select style={{ width: 130 }} options={CONFIDENCE} />
          </Form.Item>
        </Space>
      </Form>
    </Modal>
  );
}

export function ResearchPanel({ f, o }: PanelProps) {
  const client = useQueryClient();
  const { message } = AntApp.useApp();
  const [editing, setEditing] = useState<Finding | "new" | null>(null);
  const remove = useFounderChange((id: string) => api.removeFinding(f.id, id), "Finding removed. It stays in the history.");
  const research = useMutation({
    mutationFn: () => api.startFounderResearch({ founder_ids: [f.id], redo: true }),
    onSuccess: () => {
      message.success("Researching in the background. New findings appear here when it's done.");
      void client.invalidateQueries({ queryKey: ["founders"] });
    },
    onError: (e) => message.error(errorText(e, "Research couldn't start.")),
  });
  const topics = (o?.topics ?? []).filter((t) => f.findings.some((x) => x.topic === t.key));
  const waiting = f.research_status === "queued";
  return (
    <Card
      className="section"
      title={<SectionTitle title="Research" description="What is known, with the page each fact comes from." />}
      extra={
        <Space wrap>
          <Button onClick={() => research.mutate()} loading={research.isPending} disabled={waiting || !f.company_name}>
            {waiting ? "Waiting for research" : f.researched_at ? "Research again" : "Research with AI"}
          </Button>
          <Button icon={<PlusOutlined />} onClick={() => setEditing("new")}>
            Add finding
          </Button>
        </Space>
      }
    >
      {f.research_status === "insufficient" && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message="Not enough public evidence yet"
          description="Add what you know yourself, or leave this person for later. Nothing was made up to fill the gap."
        />
      )}
      {topics.map((t) => (
        <section key={t.key} className="founder-topic">
          <h3>{t.label}</h3>
          <ul className="plain-list">
            {f.findings
              .filter((x) => x.topic === t.key)
              .map((x) => (
                <li key={x.id} className="founder-finding">
                  <div>
                    <p>{x.statement}</p>
                    {x.excerpt && <blockquote>{x.excerpt}</blockquote>}
                    <div className="founder-source">
                      <Tag color={x.kind === "fact" ? "green" : undefined}>{x.kind === "fact" ? "Fact" : "Inference"}</Tag>
                      <span>{x.confidence} confidence</span>
                      {x.source_url ? (
                        <a href={x.source_url} target="_blank" rel="noreferrer noopener">
                          <LinkOutlined /> {labelOf(o?.source_types, x.source_type) || "Source"}
                        </a>
                      ) : (
                        <span>{x.source_type === "own_knowledge" ? "You know this" : "No source"}</span>
                      )}
                      {x.happened_on && <span>from {showDate(x.happened_on)}</span>}
                      <span>
                        checked {showDate(x.accessed_on)} by {WHO[x.actor] ?? x.actor}
                      </span>
                    </div>
                  </div>
                  <Space size={0}>
                    <Button type="text" size="small" icon={<EditOutlined />} aria-label="Correct this finding" onClick={() => setEditing(x)} />
                    <Popconfirm title="Remove this finding?" okText="Remove" onConfirm={() => remove.mutate(x.id)}>
                      <Button type="text" size="small" icon={<DeleteOutlined />} aria-label="Remove this finding" />
                    </Popconfirm>
                  </Space>
                </li>
              ))}
          </ul>
        </section>
      ))}
      {!f.findings.length && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Nothing researched yet." />}
      {f.missing_topics.length > 0 && <p className="founder-quiet founder-foot">Still unknown: {f.missing_topics.join(", ")}.</p>}
      <FindingModal f={f} o={o} editing={editing} onClose={() => setEditing(null)} />
    </Card>
  );
}
