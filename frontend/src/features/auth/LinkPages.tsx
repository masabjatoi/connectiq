import { useMutation } from "@tanstack/react-query";
import { Alert, Button, Form, Input } from "antd";
import { useEffect, useState } from "react";

import { api } from "../../api/client";
import { tokenFromHash } from "../../lib/linkToken";
import { AuthCard } from "./AuthCard";

const open = () => window.location.replace("/");

/** The link's token, taken out of the address bar at once so it doesn't stay in the browser's history. */
function useLinkToken(): string | null {
  const [token] = useState(() => tokenFromHash(window.location.hash));
  useEffect(() => {
    if (window.location.hash) window.history.replaceState(null, "", window.location.pathname);
  }, []);
  return token;
}

function Incomplete({ title }: { title: string }) {
  return (
    <AuthCard title={title}>
      <Alert type="warning" showIcon message="This link is incomplete" description="Open the whole link from the email, or ask for a new one." style={{ marginBottom: 16 }} />
      <Button block onClick={open}>
        Go to ConnectIQ
      </Button>
    </AuthCard>
  );
}

/** /verify-email#token=… A button does it, so a mail scanner that opens links can't use it up. */
export function VerifyEmailPage() {
  const token = useLinkToken();
  const verify = useMutation({ mutationFn: api.verifyEmail });
  if (!token) return <Incomplete title="Confirm your email" />;
  if (verify.isSuccess) {
    return (
      <AuthCard title="Your email is confirmed" intro="You can use it to reset your password if you ever forget it.">
        <Button type="primary" block onClick={open}>
          Go to ConnectIQ
        </Button>
      </AuthCard>
    );
  }
  return (
    <AuthCard title="Confirm your email" intro="One click, and ConnectIQ knows this address is yours.">
      {verify.isError && <Alert type="error" showIcon message={verify.error.message} style={{ marginBottom: 16 }} />}
      <Button type="primary" block loading={verify.isPending} onClick={() => verify.mutate(token)}>
        Confirm my email
      </Button>
      {verify.isError && (
        <Button block onClick={open} style={{ marginTop: 8 }}>
          Go to ConnectIQ
        </Button>
      )}
    </AuthCard>
  );
}

/** /reset-password#token=… */
export function ResetPasswordPage() {
  const token = useLinkToken();
  const reset = useMutation({ mutationFn: (password: string) => api.resetPassword(token ?? "", password), onSuccess: open });
  if (!token) return <Incomplete title="Choose a new password" />;
  return (
    <AuthCard title="Choose a new password" intro="You'll be signed in here and signed out everywhere else, including the browser extension.">
      {reset.isError && <Alert type="error" showIcon message={reset.error.message} style={{ marginBottom: 16 }} />}
      <Form layout="vertical" requiredMark={false} onFinish={({ password }: { password: string }) => reset.mutate(password)}>
        <Form.Item
          label="New password"
          name="password"
          rules={[
            { required: true, message: "Enter a new password." },
            { min: 10, message: "Use at least 10 characters." },
          ]}
        >
          <Input.Password autoComplete="new-password" autoFocus />
        </Form.Item>
        <Form.Item
          label="The same password again"
          name="again"
          dependencies={["password"]}
          rules={[
            { required: true, message: "Enter it again." },
            ({ getFieldValue }) => ({
              validator: (_, value) => (!value || value === getFieldValue("password") ? Promise.resolve() : Promise.reject(new Error("The two don't match."))),
            }),
          ]}
        >
          <Input.Password autoComplete="new-password" />
        </Form.Item>
        <Button type="primary" htmlType="submit" block loading={reset.isPending || reset.isSuccess}>
          Save and sign in
        </Button>
      </Form>
      {reset.isError && (
        <Button type="link" block onClick={open} style={{ marginTop: 8 }}>
          Back to sign in
        </Button>
      )}
    </AuthCard>
  );
}
