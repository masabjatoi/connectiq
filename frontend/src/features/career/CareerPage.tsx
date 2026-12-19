import { PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Card, Checkbox, Empty, Form, Input, Modal, Popconfirm, Space, Table, Tag, Typography } from "antd";
import dayjs from "dayjs";
import { useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, api } from "../../api/client";
import type { Resume, ResumeInput } from "../../api/types";
import { localDate } from "../../lib/dates";
import { share } from "../../lib/charts";

export function CareerPage() {
  const today = localDate();
  const [editing, setEditing] = useState<Resume | "new" | null>(null);
  const resumes = useQuery({ queryKey: ["resumes"], queryFn: api.resumes });
  // How each resume did, over the last two years of applications.
  const since = dayjs(today).subtract(729, "day").format("YYYY-MM-DD");
  const stats = useQuery({ queryKey: ["analytics", "resumes", today], queryFn: () => api.analytics(today, { since, until: today }) });

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} align="start" wrap>
        <div>
          <Typography.Title level={3} style={{ marginBottom: 4 }}>
            Career and resume
          </Typography.Title>
          <Typography.Text type="secondary">
            The resumes you send out, and how far the applications made with each one got.
          </Typography.Text>
        </div>
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setEditing("new")}>
          Add resume
        </Button>
      </Space>

      <Card title="Resume versions">
        {resumes.isError ? (
          <Alert type="error" showIcon message="Resumes couldn't be loaded." description={resumes.error.message} />
        ) : resumes.data && resumes.data.length === 0 ? (
          <Empty description="No resumes yet. Add the versions you use, so each application records which one went out. Importing your LinkedIn archive adds the file names LinkedIn recorded." />
        ) : (
          <Table
            rowKey="id"
            size="middle"
            loading={resumes.isPending}
            dataSource={resumes.data ?? []}
            pagination={false}
            onRow={(r) => ({ onClick: () => setEditing(r), style: { cursor: "pointer" } })}
            columns={[
              {
                title: "Name",
                render: (_, r) => (
                  <Space size={8}>
                    <Typography.Text strong>{r.name}</Typography.Text>
                    {r.is_default && <Tag>Default</Tag>}
                  </Space>
                ),
              },
              { title: "For", render: (_, r) => r.target_role ?? <Typography.Text type="secondary">–</Typography.Text> },
              {
                title: "File",
                render: (_, r) =>
                  r.link ? (
                    <a href={r.link} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>
                      Open
                    </a>
                  ) : (
                    <Typography.Text type="secondary">No link</Typography.Text>
                  ),
              },
              {
                title: "Used in",
                align: "right",
                width: 140,
                render: (_, r) =>
                  r.used_by ? (
                    <Link to={`/opportunities?applied=1`} onClick={(e) => e.stopPropagation()} style={{ fontVariantNumeric: "tabular-nums" }}>
                      {r.used_by} {r.used_by === 1 ? "opportunity" : "opportunities"}
                    </Link>
                  ) : (
                    <Typography.Text type="secondary">Not used yet</Typography.Text>
                  ),
              },
            ]}
          />
        )}
      </Card>

      <Card title="How far applications got, by resume" extra={<Typography.Text type="secondary">Last two years</Typography.Text>}>
        {stats.isError ? (
          <Alert type="error" showIcon message="These numbers couldn't be loaded." description={stats.error.message} />
        ) : stats.data && stats.data.resumes.length === 0 ? (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No applications in this period" />
        ) : (
          <Table
            rowKey={(r) => r.resume_id ?? "none"}
            size="small"
            loading={stats.isPending}
            pagination={false}
            dataSource={stats.data?.resumes ?? []}
            columns={[
              { title: "Resume", dataIndex: "name" },
              { title: "Applications", dataIndex: "applications", align: "right", render: (n: number) => <Num n={n} /> },
              { title: "Reached interviews", dataIndex: "interviews", align: "right", render: (n: number) => <Num n={n} /> },
              {
                title: "Interview rate",
                align: "right",
                render: (_, r) => <span style={{ fontVariantNumeric: "tabular-nums" }}>{share(r.interviews, r.applications)}</span>,
              },
              { title: "Offers", dataIndex: "offers", align: "right", render: (n: number) => <Num n={n} /> },
            ]}
          />
        )}
        <Typography.Paragraph type="secondary" style={{ marginTop: 12, marginBottom: 0, fontSize: 12 }}>
          An application counts as reaching an interview when its status is Interviewing, Offer or Accepted. With a handful of applications per resume, these rates say little yet.
        </Typography.Paragraph>
      </Card>

      <ResumeModal resume={editing} onClose={() => setEditing(null)} />
    </Space>
  );
}

function Num({ n }: { n: number }) {
  return <span style={{ fontVariantNumeric: "tabular-nums" }}>{n}</span>;
}

function ResumeModal({ resume, onClose }: { resume: Resume | "new" | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [form] = Form.useForm<ResumeInput>();
  const existing = resume && resume !== "new" ? resume : null;
  const refresh = () => {
    for (const key of ["resumes", "analytics", "opportunities"]) void queryClient.invalidateQueries({ queryKey: [key] });
  };
  const save = useMutation({
    mutationFn: (v: ResumeInput) => (existing ? api.updateResume(existing.id, v) : api.createResume(v)),
    onSuccess: () => {
      refresh();
      message.success("Saved");
      onClose();
    },
    onError: (e) => message.error(e instanceof ApiError && e.code === "career.resume_exists" ? "You already have a resume with that name." : e.message),
  });
  const remove = useMutation({
    mutationFn: () => api.deleteResume(existing?.id as string),
    onSuccess: () => {
      refresh();
      onClose();
    },
    onError: (e) => message.error(e.message),
  });
  return (
    <Modal
      open={!!resume}
      onCancel={onClose}
      destroyOnClose
      title={existing ? existing.name : "Add a resume"}
      afterOpenChange={(open) => {
        if (open) form.setFieldsValue(existing ? { ...existing } : { is_default: false });
      }}
      footer={
        <Space style={{ width: "100%", justifyContent: "space-between" }}>
          {existing ? (
            <Popconfirm
              title="Delete this resume?"
              description={existing.used_by ? "Applications that used it keep everything else; their resume becomes unknown." : undefined}
              okText="Delete"
              okButtonProps={{ danger: true }}
              onConfirm={() => remove.mutate()}
            >
              <Button danger>Delete</Button>
            </Popconfirm>
          ) : (
            <span />
          )}
          <Space>
            <Button onClick={onClose}>Cancel</Button>
            <Button type="primary" loading={save.isPending} onClick={() => form.submit()}>
              Save
            </Button>
          </Space>
        </Space>
      }
    >
      <Form form={form} layout="vertical" onFinish={(v) => save.mutate(v)} requiredMark={false}>
        <Form.Item name="name" label="Name" rules={[{ required: true, whitespace: true, message: "Name it" }]}>
          <Input maxLength={120} placeholder="Backend, remote, 2026" />
        </Form.Item>
        <Form.Item name="target_role" label="Made for">
          <Input maxLength={200} placeholder="Backend and platform roles" />
        </Form.Item>
        <Form.Item
          name="link"
          label="Where the file is"
          extra="A link to the file in your Drive, Dropbox or similar. ConnectIQ doesn't store the file itself."
          rules={[{ type: "url", message: "Use a full link, starting with https://" }]}
        >
          <Input maxLength={2000} placeholder="https://" />
        </Form.Item>
        <Form.Item name="notes" label="Notes">
          <Input.TextArea autoSize={{ minRows: 2, maxRows: 6 }} maxLength={4000} />
        </Form.Item>
        <Form.Item name="is_default" valuePropName="checked">
          <Checkbox>Use for new opportunities unless I choose another</Checkbox>
        </Form.Item>
      </Form>
    </Modal>
  );
}
