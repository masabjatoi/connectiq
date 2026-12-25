import { Alert, Button, Form, Input, Segmented, Typography } from "antd";
import { useState } from "react";

import { ApiError, api } from "../../api/client";
import type { User } from "../../api/types";
import { AuthCard } from "./AuthCard";
import { useAuthOptions } from "./useMe";

interface Props {
  onSignedIn: (user: User) => void;
}

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong.");

function ForgotPassword({ onBack }: { onBack: () => void }) {
  const options = useAuthOptions();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sentTo, setSentTo] = useState<string | null>(null);

  async function submit({ email }: { email: string }) {
    setBusy(true);
    setError(null);
    try {
      await api.forgotPassword(email);
      setSentTo(email);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const back = (
    <Button type="link" block onClick={onBack} style={{ marginTop: 8 }}>
      Back to sign in
    </Button>
  );
  if (options.data && !options.data.email_ready) {
    return (
      <AuthCard title="Reset your password">
        <Alert
          type="info"
          showIcon
          message="This ConnectIQ can't send email yet"
          description={
            <>
              The person who runs it can make you a link instead, by running this on the server:
              <Typography.Paragraph code copyable style={{ margin: "8px 0 0", overflowWrap: "anywhere" }}>
                docker compose exec api python -m app.account_link reset you@example.com
              </Typography.Paragraph>
            </>
          }
        />
        {back}
      </AuthCard>
    );
  }
  if (sentTo) {
    return (
      <AuthCard
        title="Check your email"
        intro={`If ${sentTo} has an account, a link to choose a new password is on its way. It works for 1 hour. Look in spam if it doesn't arrive in a few minutes.`}
      >
        {back}
      </AuthCard>
    );
  }
  return (
    <AuthCard title="Reset your password" intro="Enter your email and we'll send you a link to choose a new password.">
      {error && <Alert type="error" showIcon message={error} style={{ marginBottom: 16 }} />}
      <Form layout="vertical" onFinish={submit} requiredMark={false}>
        <Form.Item label="Email" name="email" rules={[{ required: true, type: "email", message: "Enter a valid email address." }]}>
          <Input autoComplete="email" autoFocus />
        </Form.Item>
        <Button type="primary" htmlType="submit" block loading={busy}>
          Send the link
        </Button>
      </Form>
      {back}
    </AuthCard>
  );
}

export function AuthPage({ onSignedIn }: Props) {
  const options = useAuthOptions();
  const [mode, setMode] = useState<"signin" | "register" | "forgot">("signin");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(values: { email: string; password: string }) {
    setBusy(true);
    setError(null);
    try {
      const user = mode === "signin" ? await api.login(values.email, values.password) : await api.register(values.email, values.password);
      onSignedIn(user);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  if (mode === "forgot") return <ForgotPassword onBack={() => setMode("signin")} />;
  return (
    <AuthCard intro="Your LinkedIn network, outreach and job search in one place.">
      {options.data?.registration_open !== false && (
        <Segmented
          block
          value={mode}
          onChange={(value) => {
            setMode(value as "signin" | "register");
            setError(null);
          }}
          options={[
            { label: "Sign in", value: "signin" },
            { label: "Create account", value: "register" },
          ]}
          style={{ marginBottom: 16 }}
        />
      )}
      {error && <Alert type="error" showIcon message={error} style={{ marginBottom: 16 }} />}
      <Form layout="vertical" onFinish={submit} requiredMark={false}>
        <Form.Item label="Email" name="email" rules={[{ required: true, type: "email", message: "Enter a valid email address." }]}>
          <Input autoComplete="email" />
        </Form.Item>
        <Form.Item
          label="Password"
          name="password"
          rules={[{ required: true, message: "Enter your password." }, ...(mode === "register" ? [{ min: 10, message: "Use at least 10 characters." }] : [])]}
        >
          <Input.Password autoComplete={mode === "signin" ? "current-password" : "new-password"} />
        </Form.Item>
        <Button type="primary" htmlType="submit" block loading={busy}>
          {mode === "signin" ? "Sign in" : "Create account"}
        </Button>
      </Form>
      {mode === "signin" && (
        <Button type="link" block onClick={() => setMode("forgot")} style={{ marginTop: 8 }}>
          Forgot your password?
        </Button>
      )}
    </AuthCard>
  );
}
