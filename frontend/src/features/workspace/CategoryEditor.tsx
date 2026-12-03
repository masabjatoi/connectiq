import { Alert, Button, Modal, Select, Space, Tag, Typography } from "antd";
import { useEffect, useState } from "react";

import type { Category } from "../../api/types";

interface Props {
  open: boolean;
  heading: string;
  /** What the change applies to, in plain words. */
  scope: string;
  categories: Category[];
  initial: string[];
  /** What the rules said, shown when the person was edited before. */
  automatic?: string[];
  saving: boolean;
  error?: string | null;
  onSave: (categories: string[]) => void;
  onReset?: () => void;
  onClose: () => void;
}

const ALONE = new Set(["other", "unknown"]);

/** Pick up to five categories. "Other" and "Unknown" stand alone, as the server requires. */
export function CategoryEditor({ open, heading, scope, categories, initial, automatic, saving, error, onSave, onReset, onClose }: Props) {
  const [value, setValue] = useState<string[]>(initial);
  useEffect(() => {
    if (open) setValue(initial);
  }, [open, initial]);
  const labels = Object.fromEntries(categories.map((c) => [c.key, c.label]));
  const mixesAlone = value.some((v) => ALONE.has(v)) && value.length > 1;

  return (
    <Modal
      open={open}
      title={heading}
      okText="Save"
      onOk={() => onSave(value)}
      okButtonProps={{ disabled: value.length === 0 || mixesAlone, loading: saving }}
      onCancel={onClose}
      destroyOnClose
      footer={(_, { OkBtn, CancelBtn }) => (
        <Space>
          {onReset && (
            <Button type="link" onClick={onReset} disabled={saving}>
              Undo my fix
            </Button>
          )}
          <CancelBtn />
          <OkBtn />
        </Space>
      )}
    >
      <Space direction="vertical" style={{ width: "100%" }}>
        <Select
          mode="multiple"
          optionFilterProp="label"
          autoFocus
          maxCount={5}
          style={{ width: "100%" }}
          placeholder="Choose categories"
          value={value}
          options={categories.map((c) => ({ label: c.label, value: c.key }))}
          onChange={setValue}
          aria-label="Categories"
        />
        {mixesAlone && <Typography.Text type="danger">"Other" and "Unknown" can't be combined with other categories.</Typography.Text>}
        <Typography.Text type="secondary">{scope}</Typography.Text>
        {automatic && (
          <Typography.Text type="secondary">
            The rules said: {automatic.map((k) => <Tag key={k}>{labels[k] ?? k}</Tag>)}
          </Typography.Text>
        )}
        {error && <Alert type="error" showIcon message={error} />}
      </Space>
    </Modal>
  );
}
