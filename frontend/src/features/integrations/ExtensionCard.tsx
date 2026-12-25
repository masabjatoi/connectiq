import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Input, List, Popconfirm, Skeleton, Space, Typography } from "antd";
import dayjs from "dayjs";
import { useState } from "react";

import { ApiError, api } from "../../api/client";
import { Section } from "../../components/PageHeader";

/** Approving a browser: you type the code it shows, so a link someone else sent you can't connect their browser. */
export function PairingCard({ pairingId, onDone }: { pairingId: string; onDone: () => void }) {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [code, setCode] = useState("");
  const pairing = useQuery({ queryKey: ["pairing", pairingId], queryFn: () => api.pairing(pairingId) });
  const approve = useMutation({
    mutationFn: () => api.approvePairing(pairingId, code.trim()),
    onSuccess: () => {
      message.success("Approved. The extension connects in a few seconds.");
      void queryClient.invalidateQueries({ queryKey: ["extension-installations"] });
      onDone();
    },
  });
  if (pairing.isPending) return <Skeleton active />;
  if (pairing.isError) {
    return <Alert type="warning" showIcon closable onClose={onDone} message="This pairing request has expired" description="Start again from the ConnectIQ extension." />;
  }
  const p = pairing.data;
  const error = approve.error instanceof ApiError ? approve.error.message : approve.error ? "That didn't work. Try again." : null;
  return (
    <Section title={`Connect ${p.name}?`} description="Only continue if you just started this from the ConnectIQ extension in your own browser.">
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        <Typography.Text>
          It will be able to look up people in your ConnectIQ, add notes, save posts and see what&apos;s due. It can&apos;t send anything, change settings or see your password.
        </Typography.Text>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            approve.mutate();
          }}
        >
          <Space wrap>
            <Input
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
              placeholder="Code, like BCDF-2345"
              aria-label="Code shown in the extension"
              maxLength={12}
              style={{ width: 200 }}
              autoFocus
            />
            <Button type="primary" htmlType="submit" disabled={code.replace(/[^A-Z0-9]/g, "").length !== 8} loading={approve.isPending}>
              Approve
            </Button>
            <Button onClick={onDone}>Not me</Button>
          </Space>
        </form>
        {error && <Alert type="error" showIcon message={error} />}
      </Space>
    </Section>
  );
}

export function ExtensionCard() {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const list = useQuery({ queryKey: ["extension-installations"], queryFn: api.extensionInstallations });
  const revoke = useMutation({
    mutationFn: api.revokeExtension,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["extension-installations"] }),
    onError: () => message.error("That didn't work. Try again."),
  });
  return (
    <Section title="Browser extension" description="Look up the person you're viewing, add a note or save a post without leaving the page. It never reads or changes LinkedIn.">
      {list.isPending ? (
        <Skeleton active />
      ) : list.isError ? (
        <Alert type="error" showIcon message="Your extensions couldn't be loaded." />
      ) : (
        <List
          locale={{ emptyText: "No browser is connected. Install the extension, open it and choose Connect." }}
          dataSource={list.data}
          renderItem={(i) => (
            <List.Item
              actions={[
                <Popconfirm
                  key="revoke"
                  title="Disconnect this browser?"
                  description="It stops working at once. You can pair it again later."
                  okText="Disconnect"
                  onConfirm={() => revoke.mutate(i.id)}
                >
                  <Button size="small">Disconnect</Button>
                </Popconfirm>,
              ]}
            >
              <List.Item.Meta
                title={i.name}
                description={[
                  i.last_seen_at && `Last used ${dayjs(i.last_seen_at).format("D MMM, HH:mm")}`,
                  i.expires_at && `Pair again by ${dayjs(i.expires_at).format("D MMM YYYY")}`,
                  i.version && `Version ${i.version}`,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              />
            </List.Item>
          )}
        />
      )}
    </Section>
  );
}
