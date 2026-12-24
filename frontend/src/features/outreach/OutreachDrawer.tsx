import { CheckOutlined, CopyOutlined, DeleteOutlined, EditOutlined, LinkOutlined, MailOutlined, PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App as AntApp,
  Button,
  DatePicker,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Skeleton,
  Space,
  Tag,
  Typography,
} from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, api } from "../../api/client";
import type { OutreachMessage, OutreachRecord } from "../../api/types";
import { localDate, showDate, showDateTime } from "../../lib/dates";

export const STATUS_COLOR: Record<string, string> = {
  researching: "default",
  not_contacted: "default",
  awaiting_approval: "gold",
  draft_ready: "blue",
  contacted: "processing",
  awaiting_response: "processing",
  follow_up_due: "orange",
  replied: "cyan",
  interested: "green",
  meeting_scheduled: "green",
  opportunity_identified: "purple",
  not_interested: "default",
  closed: "default",
  do_not_contact: "red",
};

const STATE_LABEL: Record<OutreachMessage["state"], string> = {
  draft: "Draft, not approved",
  approved: "Approved, not sent",
  sent: "You sent",
  received: "They replied",
};

function errorText(e: unknown, fallback: string): string {
  return e instanceof ApiError ? e.message : fallback;
}

function DraftEditor({ o, m, onChanged }: { o: OutreachRecord; m: OutreachMessage; onChanged: () => void }) {
  const { message } = AntApp.useApp();
  const [editing, setEditing] = useState(m.state === "draft" && m.source === "template" && /\[[^\]\n]{1,80}\]/.test(m.body));
  const [text, setText] = useState(m.body);
  const [sentAt, setSentAt] = useState<Dayjs | null>(null);
  const save = useMutation({
    mutationFn: () => api.editDraft(o.id, m.id, text),
    onSuccess: () => {
      setEditing(false);
      onChanged();
    },
    onError: (e) => message.error(errorText(e, "The draft couldn't be saved.")),
  });
  const approve = useMutation({
    mutationFn: () => api.approveDraft(o.id, m.id),
    onSuccess: onChanged,
    onError: (e) => message.error(errorText(e, "The draft couldn't be approved.")),
  });
  const remove = useMutation({ mutationFn: () => api.deleteDraft(o.id, m.id), onSuccess: onChanged });
  const sent = useMutation({
    mutationFn: () => api.markSent(o.id, m.id, sentAt ? sentAt.toISOString() : null),
    onSuccess: () => {
      message.success("Recorded as sent.");
      onChanged();
    },
    onError: (e) => message.error(errorText(e, "Couldn't record it as sent.")),
  });
  const copy = async () => {
    await navigator.clipboard.writeText(m.body);
    message.success("Copied. Paste it into LinkedIn or your email, send it yourself, then mark it as sent here.");
  };
  const mailto = o.contact.email
    ? `mailto:${encodeURIComponent(o.contact.email)}?body=${encodeURIComponent(m.body)}${m.subject ? `&subject=${encodeURIComponent(m.subject)}` : ""}`
    : null;
  const placeholders = (m.body.match(/\[[^\]\n]{1,80}\]/g) ?? []).length;
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      {editing ? (
        <>
          <Input.TextArea value={text} onChange={(e) => setText(e.target.value)} autoSize={{ minRows: 6, maxRows: 18 }} maxLength={8000} showCount />
          <Space wrap>
            <Button type="primary" loading={save.isPending} onClick={() => save.mutate()} disabled={!text.trim()}>
              Save draft
            </Button>
            <Button onClick={() => { setText(m.body); setEditing(false); }}>Cancel</Button>
          </Space>
        </>
      ) : (
        <>
          <Typography.Paragraph style={{ whiteSpace: "pre-wrap", marginBottom: 0 }}>{m.body}</Typography.Paragraph>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {m.body.length.toLocaleString()} characters{m.body.length > 300 ? " (LinkedIn connection notes allow 300)" : ""}
          </Typography.Text>
          {m.state === "draft" && placeholders > 0 && (
            <Alert type="warning" showIcon message={`Replace the ${placeholders} part${placeholders === 1 ? "" : "s"} in [square brackets] with your own words before approving.`} />
          )}
          <Space wrap>
            <Button icon={<EditOutlined />} onClick={() => setEditing(true)}>
              Edit
            </Button>
            {m.state === "draft" && (
              <Button type="primary" icon={<CheckOutlined />} loading={approve.isPending} disabled={placeholders > 0} onClick={() => approve.mutate()}>
                Approve
              </Button>
            )}
            {m.state === "approved" && (
              <>
                <Button icon={<CopyOutlined />} onClick={() => void copy()}>
                  Copy text
                </Button>
                {o.channel === "linkedin" && o.contact.profile_url && (
                  <Button icon={<LinkOutlined />} href={o.contact.profile_url} target="_blank" rel="noreferrer">
                    Open their LinkedIn
                  </Button>
                )}
                {o.channel === "email" && mailto && (
                  <Button icon={<MailOutlined />} href={mailto}>
                    Open in your email app
                  </Button>
                )}
              </>
            )}
            <Popconfirm title="Delete this draft?" onConfirm={() => remove.mutate()}>
              <Button danger icon={<DeleteOutlined />}>
                Delete
              </Button>
            </Popconfirm>
          </Space>
          {m.state === "approved" && (
            <Space wrap>
              <DatePicker showTime value={sentAt} onChange={setSentAt} placeholder="Sent just now" disabledDate={(d) => d.isAfter(dayjs())} />
              <Button type="primary" loading={sent.isPending} onClick={() => sent.mutate()}>
                I sent it
              </Button>
            </Space>
          )}
        </>
      )}
    </Space>
  );
}

function ReplyModal({ o, open, onClose, onDone }: { o: OutreachRecord; open: boolean; onClose: () => void; onDone: () => void }) {
  const [form] = Form.useForm<{ body: string; response: string; received_at?: Dayjs }>();
  const { message } = AntApp.useApp();
  const log = useMutation({
    mutationFn: (v: { body: string; response: string; received_at?: Dayjs }) =>
      api.logReply(o.id, v.body, v.response, v.received_at ? v.received_at.toISOString() : null),
    onSuccess: () => {
      onClose();
      onDone();
    },
    onError: (e) => message.error(errorText(e, "The reply couldn't be saved.")),
  });
  return (
    <Modal open={open} title="Log their reply" okText="Save" onOk={() => form.submit()} onCancel={onClose} confirmLoading={log.isPending} destroyOnClose>
      <Form
        form={form}
        layout="vertical"
        preserve={false}
        initialValues={{ response: "neutral", received_at: o.reply_detected_at ? dayjs(o.reply_detected_at) : undefined }}
        onFinish={(v) => log.mutate(v)}
      >
        <Form.Item name="body" label="What they wrote (or a summary)" rules={[{ required: true, message: "Add their reply or a short summary." }]}>
          <Input.TextArea rows={4} maxLength={8000} />
        </Form.Item>
        <Form.Item name="response" label="How did they respond?">
          <Select
            options={[
              { value: "positive", label: "Positive: interested" },
              { value: "neutral", label: "Neutral" },
              { value: "negative", label: "Negative: not interested" },
            ]}
          />
        </Form.Item>
        <Form.Item name="received_at" label="When">
          <DatePicker showTime disabledDate={(d) => d.isAfter(dayjs())} placeholder="Just now" />
        </Form.Item>
      </Form>
    </Modal>
  );
}

/** They haven't answered: writing again needs a real reason, and optionally a day to do it. */
function WriteAgainModal({
  o,
  open,
  onClose,
  onSave,
}: {
  o: OutreachRecord;
  open: boolean;
  onClose: () => void;
  onSave: (body: { follow_up_reason: string; next_follow_up_on?: string }) => void;
}) {
  const [form] = Form.useForm<{ reason: string; on?: Dayjs | null }>();
  return (
    <Modal open={open} title="Why write again?" okText="Save" onOk={() => form.submit()} onCancel={onClose} destroyOnClose>
      <Form
        form={form}
        layout="vertical"
        preserve={false}
        requiredMark={false}
        initialValues={{ reason: o.follow_up_reason ?? "", on: o.next_follow_up_on ? dayjs(o.next_follow_up_on) : null }}
        onFinish={(v) => {
          onSave({ follow_up_reason: v.reason.trim(), ...(v.on ? { next_follow_up_on: v.on.format("YYYY-MM-DD") } : {}) });
          onClose();
        }}
      >
        <Form.Item
          name="reason"
          label="Your reason"
          extra="Something new for them, such as an opening they mentioned. No answer yet isn't a reason."
          rules={[{ required: true, whitespace: true, message: "Say why you'd write to them again." }]}
        >
          <Input.TextArea rows={3} maxLength={500} />
        </Form.Item>
        <Form.Item name="on" label="On a certain day (optional)">
          <DatePicker disabledDate={(d) => d.isBefore(dayjs().startOf("day"))} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

export function OutreachDrawer({ id, onClose }: { id: string | null; onClose: () => void }) {
  const today = localDate();
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [replyOpen, setReplyOpen] = useState(false);
  const [againOpen, setAgainOpen] = useState(false);
  const record = useQuery({ queryKey: ["outreach", "one", id], queryFn: () => api.outreach(today, id!), enabled: !!id });
  const options = useQuery({ queryKey: ["outreach-options"], queryFn: api.outreachOptions, staleTime: Infinity });
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["outreach"] });
    void queryClient.invalidateQueries({ queryKey: ["inbox"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    if (record.data) void queryClient.invalidateQueries({ queryKey: ["contact-outreach", record.data.contact.id] });
  };
  const update = useMutation({
    mutationFn: (body: Parameters<typeof api.updateOutreach>[2]) => api.updateOutreach(today, id!, body),
    onSuccess: refresh,
    onError: (e) => message.error(errorText(e, "Couldn't save.")),
  });
  const draft = useMutation({
    mutationFn: (body: string | null) => api.addDraft(today, id!, body),
    onSuccess: refresh,
    onError: (e) => message.error(errorText(e, "Couldn't add a draft.")),
  });
  const remove = useMutation({
    mutationFn: () => api.deleteOutreach(id!),
    onSuccess: () => {
      refresh();
      onClose();
    },
    onError: (e) => message.error(errorText(e, "Couldn't delete it.")),
  });
  const o = record.data;
  const finished = o ? ["not_interested", "closed", "do_not_contact"].includes(o.status) : false;
  const statusLabel = (k: string) => options.data?.statuses.find((s) => s.key === k)?.label ?? k;
  return (
    <Drawer open={!!id} onClose={onClose} width={720} title={o ? `${o.purpose_label}: ${o.contact.full_name ?? "(no name)"}` : "Outreach"} destroyOnClose>
      {!o ? (
        <Skeleton active />
      ) : (
        <Space direction="vertical" size="large" style={{ width: "100%" }}>
          <Descriptions size="small" column={1} bordered>
            <Descriptions.Item label="Person">
              <Link to={`/connections/${o.contact.id}`}>{o.contact.full_name ?? "(no name)"}</Link>
              <Typography.Text type="secondary"> · {[o.contact.position, o.contact.company_name].filter(Boolean).join(" · ")}</Typography.Text>
            </Descriptions.Item>
            <Descriptions.Item label="Status">
              <Space wrap>
                <Tag color={STATUS_COLOR[o.effective_status]}>{o.status_label}</Tag>
                <Select
                  size="small"
                  style={{ width: 220 }}
                  placeholder="Change status"
                  value={null}
                  onChange={(v: string) => update.mutate({ status: v })}
                  options={(options.data?.manual_statuses ?? []).filter((s) => s !== o.status).map((s) => ({ value: s, label: statusLabel(s) }))}
                />
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label="Channel">{o.channel === "linkedin" ? "LinkedIn" : o.channel}</Descriptions.Item>
            {o.follow_up_reason && (
              <Descriptions.Item label="Writing again">
                <Space direction="vertical" size={4}>
                  <Typography.Text>{o.follow_up_reason}</Typography.Text>
                  <Space wrap>
                    {o.next_follow_up_on && <Typography.Text type="secondary">On {showDate(o.next_follow_up_on)}</Typography.Text>}
                    <Button size="small" onClick={() => setAgainOpen(true)}>
                      Change
                    </Button>
                    <Button size="small" type="text" onClick={() => update.mutate({ clear_follow_up: true })}>
                      Don't write again
                    </Button>
                  </Space>
                </Space>
              </Descriptions.Item>
            )}
          </Descriptions>

          <Alert type="info" showIcon message="Suggested next step" description={o.next_step} />
          {o.reply_detected_at && (
            <Alert
              type="success"
              showIcon
              message={`Your LinkedIn archive shows a message from them on ${showDate(o.reply_detected_at)}.`}
              action={<Button size="small" onClick={() => setReplyOpen(true)}>Log it as their reply</Button>}
            />
          )}

          <div>
            <Typography.Title level={5}>Messages</Typography.Title>
            {!o.messages?.length ? (
              <Empty description="No messages yet." />
            ) : (
              <Space direction="vertical" style={{ width: "100%" }}>
                {o.messages.map((m) => (
                  <div
                    key={m.id}
                    style={{
                      border: "1px solid #f0f0f0",
                      borderLeft: `3px solid ${m.direction === "inbound" ? "#13c2c2" : m.state === "sent" ? "#1677ff" : "#faad14"}`,
                      borderRadius: 6,
                      padding: 12,
                    }}
                  >
                    <Space style={{ marginBottom: 8 }} wrap>
                      <Tag>{STATE_LABEL[m.state]}</Tag>
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        {showDateTime(m.occurred_at ?? m.created_at)}
                        {m.source === "template" && m.state !== "sent" ? " · from a template" : ""}
                      </Typography.Text>
                    </Space>
                    {m.state === "draft" || m.state === "approved" ? (
                      <DraftEditor key={`${m.id}:${m.updated_at}`} o={o} m={m} onChanged={refresh} />
                    ) : (
                      <Typography.Paragraph style={{ whiteSpace: "pre-wrap", marginBottom: 0 }}>{m.body}</Typography.Paragraph>
                    )}
                  </div>
                ))}
              </Space>
            )}
          </div>

          {!finished && (
            <Space wrap>
              {o.unanswered && !o.follow_up_reason ? (
                <Button onClick={() => setAgainOpen(true)}>I have a reason to write again</Button>
              ) : (
                <Button icon={<PlusOutlined />} loading={draft.isPending} onClick={() => draft.mutate(null)}>
                  {o.follow_up_reason ? "Draft the message" : o.last_contacted_at ? "Draft an answer" : "Draft from a template"}
                </Button>
              )}
              <Button onClick={() => setReplyOpen(true)} disabled={!o.last_contacted_at}>
                Log their reply
              </Button>
            </Space>
          )}

          <Form layout="vertical" initialValues={{ notes: o.notes ?? "" }} onFinish={(v: { notes: string }) => update.mutate({ notes: v.notes.trim() || null })}>
            <Form.Item name="notes" label="Notes">
              <Input.TextArea rows={3} maxLength={4000} />
            </Form.Item>
            <Space>
              <Button htmlType="submit" loading={update.isPending}>
                Save notes
              </Button>
              <Popconfirm title="Delete this outreach? Only possible when nothing was sent or received." onConfirm={() => remove.mutate()}>
                <Button danger type="text">
                  Delete outreach
                </Button>
              </Popconfirm>
            </Space>
          </Form>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            ConnectIQ never sends messages. You approve a draft, send it yourself, then mark it as sent here.
          </Typography.Text>
          <WriteAgainModal o={o} open={againOpen} onClose={() => setAgainOpen(false)} onSave={(body) => update.mutate(body)} />
          <ReplyModal o={o} open={replyOpen} onClose={() => setReplyOpen(false)} onDone={refresh} />
        </Space>
      )}
    </Drawer>
  );
}
