import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Descriptions, Form, Input, Modal, Skeleton, Space, Tag, Typography } from "antd";
import { useState } from "react";

import { api } from "../../api/client";
import { Section } from "../../components/PageHeader";
import { SendLinkButton } from "./EmailConfirmation";
import { forgetAccount, useMe } from "./useMe";

function DeleteAccount() {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [open, setOpen] = useState(false);
  const [form] = Form.useForm<{ password: string }>();
  const remove = useMutation({
    mutationFn: api.deleteAccount,
    onSuccess: () => {
      message.success("Your account is closed and its data is being deleted.", 8);
      window.history.replaceState(null, "", "/");
      forgetAccount(queryClient);
    },
  });
  const close = () => {
    setOpen(false);
    remove.reset();
    form.resetFields();
  };
  return (
    <Section title="Delete account" description="Removes your account and everything in it. This can't be undone.">
      <Button danger onClick={() => setOpen(true)}>
        Delete my account
      </Button>
      <Modal
        open={open}
        title="Delete your account?"
        okText="Delete everything"
        okButtonProps={{ danger: true, loading: remove.isPending }}
        onOk={() => form.submit()}
        onCancel={close}
        destroyOnHidden
      >
        <Typography.Paragraph>
          This deletes your people, companies, conversations, opportunities, resumes, saved posts, drafts and imports. Posts waiting to go out on LinkedIn are cancelled, and the
          LinkedIn and browser extension connections are removed.
        </Typography.Paragraph>
        <Typography.Paragraph type="secondary">
          Nothing changes on LinkedIn itself. Database backups made by the person who runs this ConnectIQ aren't changed.
        </Typography.Paragraph>
        {remove.isError && <Alert type="error" showIcon message={remove.error.message} style={{ marginBottom: 16 }} />}
        <Form form={form} layout="vertical" requiredMark={false} onFinish={({ password }) => remove.mutate(password)}>
          <Form.Item label="Your password, to confirm" name="password" rules={[{ required: true, message: "Enter your password." }]}>
            <Input.Password autoComplete="current-password" />
          </Form.Item>
        </Form>
      </Modal>
    </Section>
  );
}

function ResetByEmail({ email }: { email: string }) {
  const { message } = AntApp.useApp();
  const send = useMutation({
    mutationFn: () => api.forgotPassword(email),
    onSuccess: () => message.success("Link sent. It works for 1 hour."),
    onError: (e) => message.error(e.message),
  });
  return (
    <Button size="small" loading={send.isPending} onClick={() => send.mutate()}>
      Email me a link to change it
    </Button>
  );
}

/** Settings > Account: your email, your password, and closing the account. */
export function AccountSettings() {
  const me = useMe();
  if (!me.data) return <Skeleton active />;
  const { email, email_verified: verified, email_ready: ready } = me.data;
  return (
    <div className="page-stack">
      <Section title="Sign-in" description="The email and password you use for ConnectIQ. They have nothing to do with your LinkedIn login.">
        <Descriptions layout="vertical" colon={false} column={1}>
          <Descriptions.Item label="Email">
            <Space wrap>
              <span style={{ overflowWrap: "anywhere" }}>{email}</span>
              {verified ? <Tag color="green">Confirmed</Tag> : <Tag>Not confirmed</Tag>}
              {!verified && ready && <SendLinkButton size="small" />}
            </Space>
          </Descriptions.Item>
          <Descriptions.Item label="Password">
            {ready ? (
              <ResetByEmail email={email} />
            ) : (
              <Typography.Text type="secondary">Changing it by email needs the email settings (SMTP_HOST and EMAIL_FROM) on the server.</Typography.Text>
            )}
          </Descriptions.Item>
        </Descriptions>
      </Section>
      <DeleteAccount />
    </div>
  );
}
