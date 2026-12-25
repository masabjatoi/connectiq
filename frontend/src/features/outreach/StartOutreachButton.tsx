import { SendOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App as AntApp, Button, Form, Input, Modal, Select, Switch } from "antd";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { ApiError, api } from "../../api/client";
import { localDate } from "../../lib/dates";

// The purpose that fits each daily objective best, as a starting point.
const PURPOSE_FOR_OBJECTIVE: Record<string, string> = {
  remote_jobs_pakistan: "job",
  international_remote_jobs: "job",
  full_time_jobs: "job",
  part_time_jobs: "job",
  freelance_contract: "freelance",
  founders: "networking",
  recruiters_hiring_managers: "job",
  referrals: "referral",
  consulting_clients: "consulting",
  startup_collaborators: "collaboration",
  follow_up_existing: "follow_up",
  expand_network: "networking",
};

interface Values {
  purpose: string;
  channel: string;
  notes?: string;
  with_draft: boolean;
  reason?: string;
}

interface Props {
  contactId: string;
  name?: string | null;
  objectiveKey?: string | null;
  size?: "small" | "middle";
  type?: "primary" | "default" | "link";
}

/** Open an outreach record for this person, optionally with a template draft. Nothing is sent. */
export function StartOutreachButton({ contactId, name, objectiveKey, size = "middle", type = "default" }: Props) {
  const [open, setOpen] = useState(false);
  const [needsReason, setNeedsReason] = useState(false);
  const [form] = Form.useForm<Values>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const options = useQuery({ queryKey: ["outreach-options"], queryFn: api.outreachOptions, staleTime: Infinity, enabled: open });
  const create = useMutation({
    mutationFn: (v: Values) =>
      api.createOutreach(localDate(), { contact_id: contactId, objective_key: objectiveKey ?? null, ...v, notes: v.notes?.trim() || null, reason: v.reason?.trim() || null }),
    onSuccess: (o) => {
      setOpen(false);
      void queryClient.invalidateQueries({ queryKey: ["outreach"] });
      void queryClient.invalidateQueries({ queryKey: ["contact-outreach", contactId] });
      navigate(`/outreach?open=${o.id}`);
    },
    onError: (e) => {
      const existing = e instanceof ApiError ? (e.details?.outreach_id as string | undefined) : undefined;
      if (existing) {
        setOpen(false);
        message.info("You already have open outreach with this person for this purpose. Opening it.");
        navigate(`/outreach?open=${existing}`);
        return;
      }
      if (e instanceof ApiError && e.code === "outreach.unanswered") {
        setNeedsReason(true);
        return;
      }
      message.error(e instanceof ApiError ? e.message : "The outreach couldn't be created.");
    },
  });
  return (
    <>
      <Button size={size} type={type} icon={<SendOutlined />} onClick={() => {
          setNeedsReason(false);
          setOpen(true);
        }}
      >
        Start outreach
      </Button>
      <Modal
        open={open}
        title={`Start outreach${name ? ` to ${name}` : ""}`}
        okText="Create"
        confirmLoading={create.isPending}
        onOk={() => form.submit()}
        onCancel={() => setOpen(false)}
        destroyOnClose
      >
        <Form
          form={form}
          layout="vertical"
          preserve={false}
          initialValues={{ purpose: (objectiveKey && PURPOSE_FOR_OBJECTIVE[objectiveKey]) || "networking", channel: "linkedin", with_draft: true }}
          onFinish={(v) => create.mutate(v)}
        >
          {needsReason && (
            <Form.Item
              name="reason"
              label="They haven't answered your last message. Why write again?"
              extra="Something new for them. No answer yet isn't a reason."
              rules={[{ required: true, whitespace: true, message: "Say why, or leave them be." }]}
            >
              <Input.TextArea rows={2} maxLength={500} autoFocus />
            </Form.Item>
          )}
          <Form.Item name="purpose" label="Purpose" rules={[{ required: true }]}>
            <Select options={(options.data?.purposes ?? []).map((p) => ({ value: p.key, label: p.label }))} loading={options.isPending} />
          </Form.Item>
          <Form.Item name="channel" label="Channel">
            <Select options={(options.data?.channels ?? ["linkedin", "email"]).map((c) => ({ value: c, label: c === "linkedin" ? "LinkedIn" : c.charAt(0).toUpperCase() + c.slice(1) }))} />
          </Form.Item>
          <Form.Item name="with_draft" label="Start with a template draft" valuePropName="checked" extra="You edit and approve it; ConnectIQ never sends anything.">
            <Switch />
          </Form.Item>
          <Form.Item name="notes" label="Notes">
            <Input.TextArea rows={2} maxLength={4000} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
