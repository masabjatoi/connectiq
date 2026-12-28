import { EditOutlined } from "@ant-design/icons";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Card, Empty, Form, Input, Modal, Select, Space, Tag } from "antd";
import { useState } from "react";

import { api } from "../../api/client";
import { SectionTitle } from "../../components/PageHeader";
import { localDate, showDate } from "../../lib/dates";
import { FactList } from "./FactList";
import { WHO, choices, errorText, labelOf, tidy, useFounderChange } from "./shared";
import type { PanelProps } from "./shared";
import type { PlanInput } from "./types";

function Problems({ items }: { items: string[] }) {
  if (!items.length) return null;
  return <Alert type="warning" showIcon message="Worth rewriting" description={items.join(" ")} />;
}

function PlanModal({ f, o, open, onClose }: PanelProps & { open: boolean; onClose: () => void }) {
  const [form] = Form.useForm<PlanInput>();
  const save = useFounderChange((v: PlanInput) => api.savePlan(f.id, v), "Approach saved.", onClose);
  const text = (name: keyof PlanInput, label: string, rows: number, max: number, extra?: string) => (
    <Form.Item name={name} label={label} extra={extra}>
      <Input.TextArea rows={rows} maxLength={max} showCount={name === "connection_note" || name === "first_message"} />
    </Form.Item>
  );
  return (
    <Modal open={open} title="Approach" okText="Save" width={640} onCancel={onClose} onOk={() => form.submit()} confirmLoading={save.isPending} destroyOnHidden>
      <Form form={form} layout="vertical" preserve={false} initialValues={f.plan} onFinish={(v) => save.mutate(tidy(v))}>
        <Form.Item name="strategy" label="Best way in">
          <Select allowClear options={choices(o?.strategies)} />
        </Form.Item>
        {text("reason", "Real reason to contact them", 2, 1000)}
        {text("connection_note", "Invitation note", 3, 600, "LinkedIn allows 300 characters.")}
        {text("first_message", "First message", 6, 3000, "One specific thing about their business, then one question they can answer in chat.")}
        {text("public_engagement", "What to do in public first", 2, 1000)}
        {text("contribution", "What you bring", 2, 1000)}
        {text("proposal", "Later proposal", 3, 1500)}
        {text("follow_up", "If they answer, what next", 2, 1000)}
      </Form>
    </Modal>
  );
}

export function ApproachPanel({ f, o }: PanelProps) {
  const [editing, setEditing] = useState(false);
  const client = useQueryClient();
  const { message } = AntApp.useApp();
  const draft = useMutation({
    mutationFn: () => api.draftFounderMessage(f.id, localDate()),
    onSuccess: () => {
      message.success("Draft ready for your review in Conversations. Nothing was sent.");
      for (const key of ["founders", "outreach", "contact-outreach"]) void client.invalidateQueries({ queryKey: [key] });
    },
    onError: (e) => message.error(errorText(e, "The draft couldn't be made.")),
  });
  const p = f.plan;
  const canWrite = f.connected && !f.off_limits_reason && f.reach !== "waiting" && f.reach !== "blocked";
  const lines: [string, string | null | undefined][] = [
    ["Real reason to contact", p.reason],
    ["In public first", p.public_engagement],
    ["What you bring", p.contribution],
    ["Later proposal", p.proposal],
    ["If they answer", p.follow_up],
  ];
  const empty = !p.strategy && !p.first_message && !p.connection_note && lines.every(([, v]) => !v);
  return (
    <Card
      className="section"
      title={<SectionTitle title="Approach" description="How to start. You review and send everything yourself." />}
      extra={
        <Button icon={<EditOutlined />} onClick={() => setEditing(true)}>
          {empty ? "Write approach" : "Edit"}
        </Button>
      }
    >
      {empty ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No approach yet." />
      ) : (
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          {p.strategy && <Tag color="blue">{labelOf(o?.strategies, p.strategy)}</Tag>}
          <FactList lines={lines} />
          {p.connection_note && !f.connected && (
            <div>
              <h3>Invitation note</h3>
              <p className="founder-message">{p.connection_note}</p>
              <Problems items={p.note_problems} />
            </div>
          )}
          {p.first_message && (
            <div>
              <h3>First message</h3>
              <p className="founder-message">{p.first_message}</p>
              <Problems items={p.message_problems} />
              {f.connected ? (
                <Button type="primary" disabled={!canWrite} loading={draft.isPending} onClick={() => draft.mutate()} style={{ marginTop: 8 }}>
                  Prepare as a draft
                </Button>
              ) : (
                <p className="founder-quiet">For after they accept your invitation.</p>
              )}
              {f.connected && !canWrite && <p className="founder-quiet">{f.off_limits_reason ?? f.reach_note}</p>}
            </div>
          )}
          {p.updated_at && (
            <span className="founder-quiet">
              Written by {WHO[p.actor ?? ""] ?? "you"}, {showDate(p.updated_at)}
            </span>
          )}
        </Space>
      )}
      <PlanModal f={f} o={o} open={editing} onClose={() => setEditing(false)} />
    </Card>
  );
}
