import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Form, Input, Modal, Segmented, Select } from "antd";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ApiError, api } from "../../api/client";
import { RecordSelect } from "../../components/RecordSelect";
import { choices, useFounderOptions } from "./shared";
import type { FounderInput } from "./types";

export function AddFounderModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [mode, setMode] = useState<"new" | "contact">("new");
  const [form] = Form.useForm<FounderInput>();
  const options = useFounderOptions();
  const navigate = useNavigate();
  const client = useQueryClient();
  const { message } = AntApp.useApp();
  const add = useMutation({
    mutationFn: api.addFounder,
    onSuccess: (d) => {
      void client.invalidateQueries({ queryKey: ["founders"] });
      message.success(`${d.name} added.`);
      onClose();
      navigate(`/founders/${d.id}`);
    },
  });
  const details = add.error instanceof ApiError ? add.error.details : {};
  const existing = details.founder_id ? `/founders/${String(details.founder_id)}` : details.contact_id ? `/connections/${String(details.contact_id)}?tab=research` : null;
  const filled = (v: FounderInput) => Object.fromEntries(Object.entries(v).filter(([, x]) => x)) as FounderInput;
  return (
    <Modal open={open} title="Add a founder" okText="Add" onCancel={onClose} onOk={() => form.submit()} confirmLoading={add.isPending} destroyOnHidden afterClose={() => add.reset()}>
      <Segmented
        style={{ marginBottom: 16 }}
        value={mode}
        onChange={(v) => setMode(v as "new" | "contact")}
        options={[
          { value: "new", label: "Outside my network" },
          { value: "contact", label: "One of my connections" },
        ]}
      />
      {add.isError && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 16 }}
          message={add.error.message}
          action={
            existing && (
              <Link to={existing} onClick={onClose}>
                Open
              </Link>
            )
          }
        />
      )}
      <Form form={form} layout="vertical" preserve={false} onFinish={(v) => add.mutate(filled(v))}>
        {mode === "contact" ? (
          <Form.Item name="contact_id" label="Connection" rules={[{ required: true, message: "Pick a person." }]}>
            <RecordSelect kind="contact" width="100%" />
          </Form.Item>
        ) : (
          <>
            <Form.Item name="name" label="Name" rules={[{ required: true, whitespace: true, message: "Enter a name." }]}>
              <Input maxLength={200} />
            </Form.Item>
            <Form.Item name="company_name" label="Company" rules={[{ required: true, whitespace: true, message: "Enter a company." }]}>
              <Input maxLength={200} />
            </Form.Item>
            <Form.Item name="venture_type" label="Company type">
              <Select allowClear options={choices(options.data?.venture_types)} />
            </Form.Item>
            <Form.Item name="website" label="Company website">
              <Input maxLength={2000} placeholder="https://" />
            </Form.Item>
            <Form.Item name="profile_url" label="LinkedIn profile" extra="If you connect later, this record joins their contact by this address.">
              <Input maxLength={2000} placeholder="https://www.linkedin.com/in/" />
            </Form.Item>
            <Form.Item name="country" label="Country the company is based in">
              <Input maxLength={80} />
            </Form.Item>
            <Form.Item name="city" label="City the company is based in">
              <Input maxLength={80} />
            </Form.Item>
          </>
        )}
      </Form>
    </Modal>
  );
}
