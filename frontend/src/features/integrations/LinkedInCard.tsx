import { CheckCircleFilled, MinusCircleOutlined } from "@ant-design/icons";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Popconfirm, Space, Tag, Typography } from "antd";
import dayjs from "dayjs";

import { ApiError, api } from "../../api/client";
import type { LinkedInHealth } from "../../api/types";
import { Section } from "../../components/PageHeader";

const ACCOUNT_STATUS = {
  connected: { color: "green", label: "Connected" },
  expired: { color: "orange", label: "Expired" },
  revoked: { color: "red", label: "Access removed" },
  error: { color: "red", label: "Not working" },
} as const;

const day = (iso: string | null) => (iso ? dayjs(iso).format("D MMM YYYY") : null);

export function LinkedInCard({ health }: { health: LinkedInHealth }) {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const fail = (e: Error) => message.error(e instanceof ApiError ? e.message : "That didn't work. Try again.");
  const connect = useMutation({ mutationFn: api.connectLinkedIn, onSuccess: (r) => window.location.assign(r.authorize_url), onError: fail });
  const check = useMutation({ mutationFn: api.checkLinkedIn, onSuccess: (h) => queryClient.setQueryData(["linkedin"], h), onError: fail });
  const disconnect = useMutation({
    mutationFn: api.disconnectLinkedIn,
    onSuccess: () => {
      for (const key of ["linkedin", "publications"]) void queryClient.invalidateQueries({ queryKey: [key] });
      message.success("LinkedIn disconnected");
    },
    onError: fail,
  });
  const a = health.account;
  const ready = health.configured && health.encryption_ready;
  const status = a ? ACCOUNT_STATUS[a.status] : null;

  return (
    <Section
      title="LinkedIn"
      description="Signs in through LinkedIn's official API to publish your own approved posts. ConnectIQ never sees your LinkedIn password."
      extra={
        <Space wrap>
          {a && (
            <Button loading={check.isPending} onClick={() => check.mutate()}>
              Check now
            </Button>
          )}
          {ready && (!a || a.status !== "connected") && (
            <Button type="primary" loading={connect.isPending} onClick={() => connect.mutate()}>
              {a ? "Reconnect" : "Connect LinkedIn"}
            </Button>
          )}
          {a && (
            <Popconfirm
              title="Disconnect LinkedIn?"
              description="Its access is deleted here and scheduled posts are cancelled. Your posts stay."
              okText="Disconnect"
              onConfirm={() => disconnect.mutate()}
            >
              <Button loading={disconnect.isPending}>Disconnect</Button>
            </Popconfirm>
          )}
        </Space>
      }
    >
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        {a && status ? (
          <Space wrap size={[12, 4]}>
            <Typography.Text strong>{a.name ?? "Your LinkedIn account"}</Typography.Text>
            <Tag color={status.color}>{status.label}</Tag>
            <Typography.Text type="secondary">
              {[
                `Since ${day(a.connected_at)}`,
                a.expires_at && (a.can_refresh ? "Renews by itself" : `Reconnect by ${day(a.expires_at)}`),
                a.last_checked_at && `Checked ${dayjs(a.last_checked_at).format("D MMM, HH:mm")}`,
              ]
                .filter(Boolean)
                .join(" · ")}
            </Typography.Text>
          </Space>
        ) : (
          <Typography.Text type="secondary">{ready ? "Not connected." : "Not set up yet."}</Typography.Text>
        )}
        {health.actions.length > 0 && (
          <Alert
            type="warning"
            showIcon
            message={health.actions.length === 1 ? health.actions[0] : "What to do next"}
            description={
              health.actions.length > 1 ? (
                <ul className="plain-list">
                  {health.actions.map((x) => (
                    <li key={x}>{x}</li>
                  ))}
                </ul>
              ) : undefined
            }
          />
        )}
        <div>
          <Typography.Text strong>What ConnectIQ can do with it</Typography.Text>
          <ul className="capability-list">
            {health.capabilities.map((c) => (
              <li key={c.key}>
                {c.available ? <CheckCircleFilled className="is-on" aria-label="Available" /> : <MinusCircleOutlined className="is-off" aria-label="Not available" />}
                <div>
                  <div>{c.label}</div>
                  {!c.available && (c.reason || c.action) && <Typography.Text type="secondary">{[c.reason, c.action].filter(Boolean).join(" ")}</Typography.Text>}
                </div>
              </li>
            ))}
          </ul>
        </div>
      </Space>
    </Section>
  );
}
