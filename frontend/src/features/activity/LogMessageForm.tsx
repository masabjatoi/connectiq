import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, DatePicker, Form, Input, Modal, Radio, Select, Space } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useState } from "react";

import { ApiError, api } from "../../api/client";
import type { Ref } from "../../api/types";
import { localDate } from "../../lib/dates";
import { useOnOpen } from "../../lib/useOnOpen";
import { RecordPicker } from "./ActivityForm";

interface Values {
  channel: "email" | "linkedin";
  direction: "outbound" | "inbound";
  purpose: string;
  subject?: string;
  body: string;
  occurred_at?: Dayjs | null;
  response: string;
}

/**
 * Record an email or LinkedIn message you already sent or received. It joins that person's outreach thread, so
 * Conversations and "who did I contact this week" pick it up. ConnectIQ sends nothing.
 */
export function LogMessageForm({ open, onClose, contact: preset }: { open: boolean; onClose: () => void; contact?: Ref | null }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const today = localDate();
  const [form] = Form.useForm<Values>();
  const [contact, setContact] = useState<Ref | null>(null);
  const options = useQuery({ queryKey: ["outreach-options"], queryFn: api.outreachOptions, staleTime: Infinity });
  const direction = Form.useWatch("direction", form);

  useOnOpen(open, preset?.id ?? "new", () => {
    setContact(preset ?? null);
    form.setFieldsValue({ channel: "email", direction: "outbound", purpose: "networking", response: "neutral", occurred_at: dayjs() });
  });

  const save = useMutation({
    mutationFn: (v: Values) =>
      api.logMessage(today, {
        contact_id: contact!.id,
        channel: v.channel,
        direction: v.direction,
        purpose: v.purpose,
        subject: v.subject || null,
        body: v.body,
        occurred_at: v.occurred_at ? v.occurred_at.toISOString() : null,
        response: v.direction === "inbound" ? v.response : "neutral",
      }),
    onSuccess: () => {
      message.success("Logged");
      for (const k of ["work", "activity-log", "activity-report", "outreach", "inbox", "contact-outreach", "dashboard"]) void qc.invalidateQueries({ queryKey: [k] });
      onClose();
    },
    onError: (e) => message.error(e instanceof ApiError ? e.message : "It couldn't be logged."),
  });

  return (
    <Modal
      open={open}
      onCancel={onClose}
      title="Log an email or LinkedIn message"
      okText="Log it"
      onOk={() => form.submit()}
      okButtonProps={{ disabled: !contact, loading: save.isPending }}
      destroyOnClose
      width={600}
    >
      <Alert type="info" showIcon style={{ marginBottom: 16 }} message="For a message already sent or received. ConnectIQ never sends anything itself." />
      <Form form={form} layout="vertical" onFinish={(v) => save.mutate(v)} requiredMark={false}>
        <Form.Item label="Person" required>
          <RecordPicker type="contact" value={contact} onChange={setContact} placeholder="Who it was with" />
        </Form.Item>
        <Space wrap align="start">
          <Form.Item name="channel" label="Channel">
            <Radio.Group
              optionType="button"
              options={[
                { value: "email", label: "Email" },
                { value: "linkedin", label: "LinkedIn DM" },
              ]}
            />
          </Form.Item>
          <Form.Item name="direction" label="Direction">
            <Radio.Group
              optionType="button"
              options={[
                { value: "outbound", label: "I sent it" },
                { value: "inbound", label: "I received it" },
              ]}
            />
          </Form.Item>
          <Form.Item name="occurred_at" label="When">
            <DatePicker showTime={{ format: "HH:mm" }} format="YYYY-MM-DD HH:mm" />
          </Form.Item>
        </Space>
        <Space wrap align="start">
          <Form.Item name="purpose" label="Purpose" style={{ minWidth: 220 }}>
            <Select options={(options.data?.purposes ?? []).map((p) => ({ value: p.key, label: p.label }))} />
          </Form.Item>
          {direction === "inbound" && (
            <Form.Item name="response" label="How it went" style={{ minWidth: 160 }}>
              <Select
                options={[
                  { value: "positive", label: "Positive" },
                  { value: "neutral", label: "Neutral" },
                  { value: "negative", label: "Negative" },
                ]}
              />
            </Form.Item>
          )}
        </Space>
        <Form.Item name="subject" label="Subject">
          <Input maxLength={300} />
        </Form.Item>
        <Form.Item name="body" label="Message or summary" rules={[{ required: true, message: "Paste the message or a short summary" }]}>
          <Input.TextArea rows={5} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
