import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App as AntApp, Form, Input, InputNumber, Modal, Select, Skeleton } from "antd";

import { api } from "../../api/client";
import { errorText } from "./shared";
import type { FounderSettings } from "./types";

export function FounderSettingsModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const client = useQueryClient();
  const { message } = AntApp.useApp();
  const [form] = Form.useForm<FounderSettings>();
  const saved = useQuery({ queryKey: ["founders", "settings"], queryFn: api.founderSettings, enabled: open });
  const save = useMutation({
    mutationFn: api.saveFounderSettings,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["founders"] });
      message.success("Founder settings saved.");
      onClose();
    },
    onError: (e) => message.error(errorText(e)),
  });
  return (
    <Modal open={open} title="Founder settings" okText="Save" onCancel={onClose} onOk={() => form.submit()} confirmLoading={save.isPending} destroyOnHidden>
      {saved.data ? (
        <Form form={form} layout="vertical" initialValues={saved.data} onFinish={(v) => save.mutate(v)}>
          <Form.Item
            name="offer"
            label="What you can offer"
            extra="Only what you have really done. Ideas are matched against this, and the research agent writes none without it."
          >
            <Input.TextArea rows={5} maxLength={2000} />
          </Form.Item>
          <Form.Item name="hours_per_week" label="Hours a week for this" rules={[{ required: true, message: "Enter a number of hours." }]}>
            <InputNumber min={1} max={60} />
          </Form.Item>
          <Form.Item
            name="avoid_companies"
            label="Companies to leave out"
            extra="Anyone whose title or company names one of these is hidden from lists, plans and drafts. Type a name and press Enter."
          >
            <Select mode="tags" open={false} suffixIcon={null} tokenSeparators={[","]} />
          </Form.Item>
        </Form>
      ) : (
        <Skeleton active />
      )}
    </Modal>
  );
}
