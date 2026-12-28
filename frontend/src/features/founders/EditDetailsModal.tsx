import { Form, Input, Modal, Select } from "antd";

import { api } from "../../api/client";
import { choices, tidy, useFounderChange } from "./shared";
import type { PanelProps } from "./shared";
import type { FounderDetail, FounderUpdate } from "./types";

export function EditDetailsModal({ f, o, open, onClose }: PanelProps & { open: boolean; onClose: () => void }) {
  const [form] = Form.useForm<FounderUpdate>();
  const save = useFounderChange((v: FounderUpdate) => api.updateFounder(f.id, v), "Details saved.", onClose);
  const line = (name: keyof FounderUpdate, label: string, max = 300, extra?: string) => (
    <Form.Item name={name} label={label} extra={extra}>
      <Input maxLength={max} />
    </Form.Item>
  );
  const pick = (name: keyof FounderUpdate, label: string, options: { value: string; label: string }[], clear = true) => (
    <Form.Item name={name} label={label}>
      <Select allowClear={clear} options={options} />
    </Form.Item>
  );
  const submit = (values: FounderUpdate) => {
    // Send only what changed: saving an untouched status would turn a title's claim into your own decision.
    const changed = Object.entries(tidy(values)).filter(([key, value]) => value !== (f[key as keyof FounderDetail] ?? null));
    if (changed.length) save.mutate(Object.fromEntries(changed) as FounderUpdate);
    else onClose();
  };
  return (
    <Modal open={open} title="Edit details" okText="Save" onCancel={onClose} onOk={() => form.submit()} confirmLoading={save.isPending} destroyOnHidden>
      <Form form={form} layout="vertical" preserve={false} initialValues={f} onFinish={submit}>
        {!f.connected && (
          <>
            {line("name", "Name", 200)}
            {line("headline", "Title")}
            {line("company_name", "Company", 200)}
            {line("profile_url", "LinkedIn profile", 2000)}
            {line("country", "Country the company is based in", 80)}
            {line("city", "City the company is based in", 80)}
          </>
        )}
        {pick("status", "Is this a founder?", choices(o?.statuses), false)}
        {pick("role", "Role", choices(o?.roles), false)}
        {pick("venture_type", "Company type", choices(o?.venture_types))}
        {pick("company_stage", "Company stage", choices(o?.company_stages))}
        {pick("business_model", "Business model", choices(o?.business_models))}
        {line("industry", "Industry", 100)}
        {line("website", "Company website", 2000)}
        {line("off_limits_reason", "Leave this person out because", 300, "Hides them from lists, plans and drafts. Empty means they're included.")}
      </Form>
    </Modal>
  );
}
