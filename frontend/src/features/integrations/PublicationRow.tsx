import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Input, Popconfirm, Space, Tag, Typography } from "antd";
import dayjs from "dayjs";
import { useState } from "react";

import { ApiError, api } from "../../api/client";
import type { Publication } from "../../api/types";
import { actionsFor, PUBLICATION_COLOR } from "./publication";

const when = (iso: string) => dayjs(iso).format("ddd, D MMM YYYY, HH:mm");

/** One attempt to publish a post: where it stands and the one thing you can do about it. */
export function PublicationRow({ publication: p, title }: { publication: Publication; title?: React.ReactNode }) {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [url, setUrl] = useState("");
  const act = useMutation({
    mutationFn: (run: () => Promise<Publication>) => run(),
    onSuccess: () => {
      for (const key of ["publications", "content", "content-post", "linkedin"]) void queryClient.invalidateQueries({ queryKey: [key] });
    },
    onError: (e: Error) => message.error(e instanceof ApiError ? e.message : "That didn't work. Try again."),
  });
  const can = actionsFor(p);
  const time =
    p.status === "published" && p.published_at
      ? when(p.published_at)
      : p.status === "scheduled" && p.attempts > 0
        ? `Trying again ${when(p.next_attempt_at)}`
        : when(p.scheduled_for);

  return (
    <div className="publication-row">
      <div className="publication-main">
        {title}
        <Space size={8} wrap>
          <Tag color={PUBLICATION_COLOR[p.status]}>{p.status_label}</Tag>
          <Typography.Text type="secondary">{time}</Typography.Text>
          {can.includes("open") && p.published_url && (
            <a href={p.published_url} target="_blank" rel="noreferrer">
              See it on LinkedIn
            </a>
          )}
        </Space>
        {p.error_message && p.status !== "published" && <Typography.Text type="secondary">{p.error_message}</Typography.Text>}
      </div>
      {can.includes("cancel") && (
        <Popconfirm
          title="Take it out of the queue?"
          description="The post itself stays."
          okText="Cancel publishing"
          cancelText="Keep it"
          onConfirm={() => act.mutate(() => api.cancelPublication(p.id))}
        >
          <Button size="small" loading={act.isPending}>
            Cancel
          </Button>
        </Popconfirm>
      )}
      {can.includes("retry") && (
        <Button size="small" type="primary" loading={act.isPending} onClick={() => act.mutate(() => api.retryPublication(p.id))}>
          Try again
        </Button>
      )}
      {can.includes("check") && (
        <Alert
          type="warning"
          className="publication-check"
          message="Is this post on your LinkedIn profile?"
          description={
            <Space direction="vertical" style={{ width: "100%" }}>
              <span>LinkedIn didn&apos;t confirm it, so ConnectIQ won&apos;t send it again until you&apos;ve looked.</span>
              <Input placeholder="Link to the post (optional)" value={url} onChange={(e) => setUrl(e.target.value)} aria-label="Link to the post" />
              <Space wrap>
                <Button size="small" type="primary" loading={act.isPending} onClick={() => act.mutate(() => api.checkPublication(p.id, true, url.trim() || null))}>
                  Yes, it&apos;s there
                </Button>
                <Button size="small" loading={act.isPending} onClick={() => act.mutate(() => api.checkPublication(p.id, false, null))}>
                  No, it isn&apos;t
                </Button>
              </Space>
            </Space>
          }
        />
      )}
    </div>
  );
}
