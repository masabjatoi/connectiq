import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, DatePicker, Form, Input, Modal, Popconfirm, Button, Radio, Select, Space } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useEffect, useState } from "react";

import { ApiError, api } from "../../api/client";
import type { Activity, ActivityInput, Ref } from "../../api/types";
import { localDate } from "../../lib/dates";
import { useDebounced } from "../../lib/useDebounced";

const TALKS = new Set(["email", "linkedin_dm", "call", "meeting", "recruiter_conversation", "referral", "networking"]);

/** Pick a person or company by typing; the search is the same one the header uses. */
export function RecordPicker({
  type,
  value,
  onChange,
  placeholder,
}: {
  type: "contact" | "company";
  value: Ref | null;
  onChange: (r: Ref | null) => void;
  placeholder: string;
}) {
  const [text, setText] = useState("");
  const q = useDebounced(text, 250);
  const today = localDate();
  const hits = useQuery({
    queryKey: ["pick", type, q],
    queryFn: () => api.search(today, q, 8, type),
    enabled: q.trim().length >= 2,
  });
  const options = (hits.data?.groups[0]?.hits ?? []).map((h) => ({
    value: h.id,
    label: h.subtitle ? `${h.title} · ${h.subtitle}` : h.title,
    name: h.title,
  }));
  if (value && !options.some((o) => o.value === value.id)) options.unshift({ value: value.id, label: value.name, name: value.name });
  return (
    <Select
      showSearch
      allowClear
      placeholder={placeholder}
      filterOption={false}
      value={value?.id}
      onSearch={setText}
      onChange={(id) => {
        const o = options.find((x) => x.value === id);
        onChange(o ? { id: o.value, name: o.name } : null);
      }}
      loading={hits.isFetching}
      options={options}
      notFoundContent={q.trim().length >= 2 ? "Nobody found" : "Type a name"}
    />
  );
}

interface Values {
  kind: string;
  title: string;
  details?: string;
  with_name?: string;
  direction?: "outbound" | "inbound";
  status?: string;
  priority: "low" | "normal" | "high";
  due_on?: Dayjs | null;
  follow_up_on?: Dayjs | null;
  occurred_at?: Dayjs | null;
}

const day = (d?: Dayjs | null) => (d ? d.format("YYYY-MM-DD") : null);

/**
 * Add or edit an activity: a task, an email or DM you sent, a call, a meeting, a note...
 * `preset` links it to the record it was opened from.
 */
export function ActivityForm({
  open,
  onClose,
  activity,
  preset,
}: {
  open: boolean;
  onClose: () => void;
  activity?: Activity | null;
  preset?: { kind?: string; contact?: Ref | null; company?: Ref | null; opportunity?: Ref | null };
}) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const today = localDate();
  const [form] = Form.useForm<Values>();
  const [contact, setContact] = useState<Ref | null>(null);
  const [company, setCompany] = useState<Ref | null>(null);
  const options = useQuery({ queryKey: ["activity-options"], queryFn: api.activityOptions, staleTime: Infinity });
  const kind = Form.useWatch("kind", form);

  useEffect(() => {
    if (!open) return;
    const a = activity;
    form.setFieldsValue({
      kind: a?.kind ?? preset?.kind ?? "task",
      title: a?.title ?? "",
      details: a?.details ?? undefined,
      with_name: a?.with_name ?? undefined,
      direction: a?.direction ?? "outbound",
      status: a?.status,
      priority: a?.priority ?? "normal",
      due_on: a?.due_on ? dayjs(a.due_on) : null,
      follow_up_on: a?.follow_up_on ? dayjs(a.follow_up_on) : null,
      occurred_at: a?.occurred_at ? dayjs(a.occurred_at) : null,
    });
    setContact(a?.contact ?? preset?.contact ?? null);
    setCompany(a?.company ?? preset?.company ?? null);
  }, [open, activity, preset, form]);

  const refresh = () => {
    for (const k of ["activities", "work", "activity-log", "activity-report", "follow-ups", "dashboard"]) void qc.invalidateQueries({ queryKey: [k] });
  };
  const save = useMutation({
    mutationFn: (v: Values) => {
      const body: ActivityInput = {
        kind: v.kind,
        title: v.title,
        details: v.details || null,
        with_name: v.with_name || null,
        direction: TALKS.has(v.kind) ? v.direction ?? null : null,
        status: v.status ?? null,
        priority: v.priority,
        due_on: day(v.due_on),
        follow_up_on: day(v.follow_up_on),
        occurred_at: v.occurred_at ? v.occurred_at.toISOString() : null,
        contact_id: contact?.id ?? null,
        company_id: company?.id ?? null,
        opportunity_id: activity?.opportunity?.id ?? preset?.opportunity?.id ?? null,
      };
      return activity ? api.updateActivity(today, activity.id, body) : api.createActivity(today, body);
    },
    onSuccess: () => {
      message.success(activity ? "Saved" : "Added");
      refresh();
      onClose();
    },
    onError: (e) => message.error(e instanceof ApiError ? e.message : "It couldn't be saved."),
  });
  const remove = useMutation({
    mutationFn: () => api.deleteActivity(activity!.id),
    onSuccess: () => {
      message.success("Deleted");
      refresh();
      onClose();
    },
  });

  return (
    <Modal
      open={open}
      onCancel={onClose}
      title={activity ? "Edit activity" : "Add activity"}
      destroyOnClose
      width={620}
      footer={
        <Space>
          {activity && (
            <Popconfirm title="Delete this activity?" okText="Delete" okButtonProps={{ danger: true }} onConfirm={() => remove.mutate()}>
              <Button danger loading={remove.isPending}>
                Delete
              </Button>
            </Popconfirm>
          )}
          <Button onClick={onClose}>Cancel</Button>
          <Button type="primary" loading={save.isPending} onClick={() => form.submit()}>
            Save
          </Button>
        </Space>
      }
    >
      <Form form={form} layout="vertical" onFinish={(v) => save.mutate(v)} requiredMark={false}>
        <Space wrap style={{ width: "100%" }} align="start">
          <Form.Item name="kind" label="What" style={{ minWidth: 220 }}>
            <Select options={(options.data?.kinds ?? []).map((k) => ({ value: k.key, label: k.label }))} />
          </Form.Item>
          <Form.Item name="status" label="Status" style={{ minWidth: 170 }}>
            <Select allowClear placeholder="Automatic" options={(options.data?.statuses ?? []).map((k) => ({ value: k.key, label: k.label }))} />
          </Form.Item>
          <Form.Item name="priority" label="Priority">
            <Radio.Group optionType="button" options={["low", "normal", "high"].map((p) => ({ value: p, label: p.charAt(0).toUpperCase() + p.slice(1) }))} />
          </Form.Item>
        </Space>
        <Form.Item name="title" label="Title" rules={[{ required: true, message: "Give it a short title" }]}>
          <Input maxLength={300} placeholder="For example: Send portfolio to the Acme recruiter" />
        </Form.Item>
        {TALKS.has(kind) && (
          <Space wrap style={{ width: "100%" }} align="start">
            <Form.Item name="direction" label="Direction">
              <Radio.Group
                optionType="button"
                options={[
                  { value: "outbound", label: "I reached out" },
                  { value: "inbound", label: "They reached out" },
                ]}
              />
            </Form.Item>
            <Form.Item name="occurred_at" label="When it happened">
              <DatePicker showTime={{ format: "HH:mm" }} format="YYYY-MM-DD HH:mm" />
            </Form.Item>
          </Space>
        )}
        <Space wrap style={{ width: "100%" }} align="start">
          <Form.Item label="Person" style={{ minWidth: 260 }}>
            <RecordPicker type="contact" value={contact} onChange={setContact} placeholder="Link a person" />
          </Form.Item>
          <Form.Item label="Company" style={{ minWidth: 240 }}>
            <RecordPicker type="company" value={company} onChange={setCompany} placeholder="Link a company" />
          </Form.Item>
          {!contact && (
            <Form.Item name="with_name" label="Or a name" style={{ minWidth: 200 }}>
              <Input maxLength={200} placeholder="Someone not in your connections" />
            </Form.Item>
          )}
        </Space>
        <Space wrap>
          <Form.Item name="due_on" label="Due">
            <DatePicker />
          </Form.Item>
          <Form.Item name="follow_up_on" label="Follow up on">
            <DatePicker />
          </Form.Item>
        </Space>
        <Form.Item name="details" label="Notes">
          <Input.TextArea rows={4} maxLength={8000} placeholder="What was said, what you learned, what to do next" />
        </Form.Item>
      </Form>
    </Modal>
  );
}
