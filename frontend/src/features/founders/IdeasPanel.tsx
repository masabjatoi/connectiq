import { DeleteOutlined, EditOutlined, PlusOutlined } from "@ant-design/icons";
import { Button, Card, Empty, Form, Input, InputNumber, Modal, Popconfirm, Select, Space, Tag } from "antd";
import { useState } from "react";

import { api } from "../../api/client";
import { SectionTitle } from "../../components/PageHeader";
import { FactList } from "./FactList";
import { WHO, choices, labelOf, tidy, useFounderChange } from "./shared";
import type { PanelProps } from "./shared";
import type { Idea, IdeaInput } from "./types";

const FIT = [
  { value: 1, label: "Weak" },
  { value: 2, label: "Fair" },
  { value: 3, label: "Strong" },
];
const DIFFICULTY = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
];
const EMPTY = { kind: "technical", difficulty: "medium", value_fit: 2, skill_fit: 2, status: "idea", finding_ids: [] };

function IdeaModal({ f, o, editing, onClose }: PanelProps & { editing: Idea | "new" | null; onClose: () => void }) {
  const [form] = Form.useForm<IdeaInput>();
  const old = editing && editing !== "new" ? editing : null;
  const save = useFounderChange((v: IdeaInput) => (old ? api.editIdea(f.id, old.id, v) : api.addIdea(f.id, v)), "Idea saved.", onClose);
  const text = (name: keyof IdeaInput, label: string, required = false) => (
    <Form.Item name={name} label={label} rules={required ? [{ required: true, min: 3, whitespace: true, message: "Write at least a few words." }] : undefined}>
      <Input.TextArea rows={2} maxLength={600} />
    </Form.Item>
  );
  return (
    <Modal
      open={!!editing}
      title={old ? "Edit idea" : "Add an idea"}
      okText="Save"
      width={640}
      onCancel={onClose}
      onOk={() => form.submit()}
      confirmLoading={save.isPending}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        preserve={false}
        initialValues={old ?? EMPTY}
        onFinish={(v) => save.mutate({ ...tidy(v), finding_ids: v.finding_ids ?? [] })}
      >
        <Form.Item name="kind" label="Kind">
          <Select options={choices(o?.idea_kinds)} />
        </Form.Item>
        <Form.Item name="title" label="In a few words" rules={[{ required: true, min: 3, whitespace: true, message: "Name the idea." }]}>
          <Input maxLength={200} />
        </Form.Item>
        {text("what", "What you would do", true)}
        {text("why_it_matters", "Why it matters to the business")}
        <Form.Item name="finding_ids" label="Findings it rests on" extra="An idea without findings is a guess, and scores like one.">
          <Select mode="multiple" optionFilterProp="label" options={f.findings.map((x) => ({ value: x.id, label: x.statement }))} />
        </Form.Item>
        {text("evidence", "Evidence in your own words")}
        {text("skills", "Which of your skills it uses")}
        {text("founder_gain", "What they gain")}
        {text("my_gain", "What you gain")}
        {text("experiment", "The smallest first experiment")}
        {text("why_they_care", "Why they might care now")}
        <Space wrap size="middle">
          <Form.Item name="difficulty" label="Difficulty">
            <Select style={{ width: 120 }} options={DIFFICULTY} />
          </Form.Item>
          <Form.Item name="effort_hours" label="Hours to start">
            <InputNumber min={1} max={200} />
          </Form.Item>
          <Form.Item name="value_fit" label="Value to them">
            <Select style={{ width: 120 }} options={FIT} />
          </Form.Item>
          <Form.Item name="skill_fit" label="Fits your skills">
            <Select style={{ width: 120 }} options={FIT} />
          </Form.Item>
          <Form.Item name="status" label="Progress">
            <Select style={{ width: 150 }} options={choices(o?.idea_statuses)} />
          </Form.Item>
        </Space>
      </Form>
    </Modal>
  );
}

export function IdeasPanel({ f, o }: PanelProps) {
  const [editing, setEditing] = useState<Idea | "new" | null>(null);
  const remove = useFounderChange((id: string) => api.removeIdea(f.id, id), "Idea removed.");
  const open = f.ideas.filter((i) => i.status !== "dropped").length;
  const backing = (i: Idea) =>
    f.findings
      .filter((x) => i.finding_ids.includes(x.id))
      .map((x) => x.statement)
      .join(" ");
  return (
    <Card
      className="section"
      title={<SectionTitle title="How you could be useful" description="Up to three ideas. These are hypotheses until the founder confirms the need." />}
      extra={
        <Button icon={<PlusOutlined />} disabled={open >= 3} onClick={() => setEditing("new")}>
          Add idea
        </Button>
      }
    >
      {f.ideas.map((i) => (
        <article key={i.id} className={`founder-idea${i.status === "dropped" ? " is-dropped" : ""}`}>
          <div className="founder-toolbar">
            <h3>{i.title}</h3>
            <Space size={0}>
              <Button type="text" size="small" icon={<EditOutlined />} aria-label={`Edit ${i.title}`} onClick={() => setEditing(i)} />
              <Popconfirm title="Remove this idea?" okText="Remove" onConfirm={() => remove.mutate(i.id)}>
                <Button type="text" size="small" icon={<DeleteOutlined />} aria-label={`Remove ${i.title}`} />
              </Popconfirm>
            </Space>
          </div>
          <div className="founder-source">
            <Tag>{labelOf(o?.idea_kinds, i.kind)}</Tag>
            <span>{labelOf(o?.idea_statuses, i.status)}</span>
            <span>{i.difficulty} difficulty</span>
            {i.effort_hours && <span>about {i.effort_hours} h to start</span>}
            <span>by {WHO[i.actor] ?? i.actor}</span>
          </div>
          <FactList
            lines={[
              ["What", i.what],
              ["Why it matters", i.why_it_matters],
              ["Evidence", i.evidence || backing(i) || "None yet: this is a guess."],
              ["Your skills", i.skills],
              ["They gain", i.founder_gain],
              ["You gain", i.my_gain],
              ["First experiment", i.experiment],
              ["Why they might care", i.why_they_care],
            ]}
          />
        </article>
      ))}
      {!f.ideas.length && (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={f.findings.length ? "No idea yet." : "Research them first, so ideas rest on something."} />
      )}
      <IdeaModal f={f} o={o} editing={editing} onClose={() => setEditing(null)} />
    </Card>
  );
}
