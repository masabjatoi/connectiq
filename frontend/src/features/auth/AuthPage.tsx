import { Alert, Button, Card, Form, Input, Segmented, Typography } from "antd";
import { useState } from "react";

import { ApiError, api } from "../../api/client";
import type { User } from "../../api/types";

interface Props {
  onSignedIn: (user: User) => void;
}

export function AuthPage({ onSignedIn }: Props) {
  const [mode, setMode] = useState<"signin" | "register">("signin");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(values: { email: string; password: string }) {
    setBusy(true);
    setError(null);
    try {
      const user = mode === "signin" ? await api.login(values.email, values.password) : await api.register(values.email, values.password);
      onSignedIn(user);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", background: "#f5f7fa", padding: 16 }}>
      <Card style={{ width: "100%", maxWidth: 400 }}>
        <Typography.Title level={3} style={{ marginTop: 0 }}>
          ConnectIQ
        </Typography.Title>
        <Typography.Paragraph type="secondary">Your LinkedIn network, outreach and job search in one place.</Typography.Paragraph>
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
        {error && <Alert type="error" showIcon message={error} style={{ marginBottom: 16 }} />}
        <Form layout="vertical" onFinish={submit} requiredMark={false}>
          <Form.Item label="Email" name="email" rules={[{ required: true, type: "email", message: "Enter a valid email address." }]}>
            <Input autoComplete="email" />
          </Form.Item>
          <Form.Item
            label="Password"
            name="password"
            rules={[
              { required: true, message: "Enter your password." },
              ...(mode === "register" ? [{ min: 10, message: "Use at least 10 characters." }] : []),
            ]}
          >
            <Input.Password autoComplete={mode === "signin" ? "current-password" : "new-password"} />
          </Form.Item>
          <Button type="primary" htmlType="submit" block loading={busy}>
            {mode === "signin" ? "Sign in" : "Create account"}
          </Button>
        </Form>
      </Card>
    </div>
  );
}
