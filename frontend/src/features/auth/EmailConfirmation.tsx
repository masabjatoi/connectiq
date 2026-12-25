import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button } from "antd";

import { api } from "../../api/client";
import type { User } from "../../api/types";
import { AuthCard } from "./AuthCard";
import { useMe } from "./useMe";

export function SendLinkButton({ size }: { size?: "small" }) {
  const { message } = AntApp.useApp();
  const send = useMutation({
    mutationFn: api.sendVerification,
    onSuccess: () => message.success("Link sent. Look in spam if it doesn't arrive in a few minutes."),
    onError: (e) => message.error(e.message),
  });
  return (
    <Button size={size} loading={send.isPending} onClick={() => send.mutate()}>
      Send the link again
    </Button>
  );
}

/** A quiet reminder above every page until the address is confirmed. Only where this server can send email. */
export function EmailNotice() {
  const me = useMe();
  if (!me.data?.email_ready || me.data.email_verified) return null;
  return (
    <Alert
      type="info"
      showIcon
      closable
      message={
        <div className="email-notice">
          <span>Confirm your email address: open the link we sent to {me.data.email}.</span>
          <SendLinkButton size="small" />
        </div>
      }
      style={{ marginBottom: 16 }}
    />
  );
}

/** The whole page, where the person who runs ConnectIQ asks for a confirmed address first. */
export function ConfirmFirstPage({ user, onSignOut }: { user: User; onSignOut: () => void }) {
  const queryClient = useQueryClient();
  return (
    <AuthCard title="Confirm your email" intro={`We sent a link to ${user.email}. Open it to start using ConnectIQ.`}>
      <Button type="primary" block onClick={() => queryClient.invalidateQueries({ queryKey: ["me"] })} style={{ marginBottom: 12 }}>
        I've confirmed it
      </Button>
      <div className="auth-actions">
        <SendLinkButton />
        <Button onClick={onSignOut}>Sign out</Button>
      </div>
    </AuthCard>
  );
}
