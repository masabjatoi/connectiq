import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App as AntApp, Form, Input, Modal } from "antd";
import { useNavigate } from "react-router-dom";

import { api } from "../../api/client";
import type { SavedItem } from "../../api/types";
import { localDate } from "../../lib/dates";

/** Turn a saved post into an opportunity you can follow, linked back to the post. */
export function TrackOpportunityModal({ item, onClose }: { item: SavedItem | null; onClose: () => void }) {
  const [form] = Form.useForm<{ title: string; company_name?: string }>();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { message } = AntApp.useApp();
  const track = useMutation({
    mutationFn: async (v: { title: string; company_name?: string }) => {
      const o = await api.createOpportunity(localDate(), { title: v.title.trim(), company_name: v.company_name?.trim() || null, source_url: item!.url, status: "saved" });
      await api.updateSavedItem(item!.id, { opportunity_id: o.id });
      return o;
    },
    onSuccess: (o) => {
      message.success("Added to Opportunities");
      onClose();
      navigate(`/opportunities?open=${o.id}`);
    },
    onError: (e) => message.error(e.message),
    onSettled: () => {
      for (const key of ["saved-items", "opportunities", "dashboard"]) void queryClient.invalidateQueries({ queryKey: [key] });
    },
  });
  return (
    <Modal open={!!item} title="Track as opportunity" okText="Add" onOk={() => form.submit()} onCancel={onClose} confirmLoading={track.isPending} destroyOnClose>
      <Form form={form} layout="vertical" preserve={false} requiredMark={false} onFinish={(v) => track.mutate(v)}>
        <Form.Item name="title" label="Role or opportunity" rules={[{ required: true, whitespace: true, message: "Say what it is, such as AI Engineer." }]}>
          <Input maxLength={300} placeholder="AI Engineer" autoFocus />
        </Form.Item>
        <Form.Item name="company_name" label="Company, if you know it">
          <Input maxLength={200} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
