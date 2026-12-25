import { Card, Typography } from "antd";
import type { ReactNode } from "react";

/** The page around everything that happens before you're in: signing in, a new password, confirming an email. */
export function AuthCard({ title = "ConnectIQ", intro, children }: { title?: string; intro?: ReactNode; children?: ReactNode }) {
  return (
    <main className="auth-page">
      <Card className="auth-card">
        <Typography.Title level={3} style={{ marginTop: 0 }}>
          {title}
        </Typography.Title>
        {intro && (
          <Typography.Paragraph type="secondary" style={{ marginTop: 8 }}>
            {intro}
          </Typography.Paragraph>
        )}
        {children}
      </Card>
    </main>
  );
}
