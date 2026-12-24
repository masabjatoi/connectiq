import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, DatePicker, Empty, Popconfirm, Skeleton, Space, Typography } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, api } from "../../api/client";
import type { ContentPostDetail } from "../../api/types";
import { PublicationRow } from "./PublicationRow";
import { isActive } from "./publication";

/** Send an approved post to LinkedIn, now or at a time you pick, and see what happened to it. */
export function PublishPanel({ post, unsaved }: { post: ContentPostDetail; unsaved: boolean }) {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [at, setAt] = useState<Dayjs | null>(null);
  const linkedin = useQuery({ queryKey: ["linkedin"], queryFn: api.linkedin });
  const runs = useQuery({ queryKey: ["publications", "post", post.id], queryFn: () => api.postPublications(post.id) });
  const send = useMutation({
    mutationFn: (time: Dayjs | null) => api.publishPost(post.id, time ? time.toISOString() : null),
    onSuccess: (_, time) => {
      void queryClient.invalidateQueries({ queryKey: ["publications"] });
      void queryClient.invalidateQueries({ queryKey: ["linkedin"] });
      setAt(null);
      message.success(time ? `Scheduled for ${time.format("ddd, D MMM, HH:mm")}` : "Sending to LinkedIn");
    },
    onError: (e: Error) => message.error(e instanceof ApiError ? e.message : "That didn't work. Try again."),
  });

  if (linkedin.isPending || runs.isPending) return <Skeleton active />;
  if (linkedin.isError || runs.isError) return <Alert type="error" showIcon message="Publishing couldn't be loaded. Close the post and open it again." />;

  const publish = linkedin.data.capabilities.find((c) => c.key === "publish_member");
  const active = runs.data.some(isActive);
  let blocked: React.ReactNode = null;
  if (post.status === "published") blocked = "This post is already published.";
  else if (active) blocked = null;
  else if (!publish?.available)
    blocked = (
      <>
        {publish?.reason ?? "LinkedIn isn't connected."} <Link to="/integrations">Open Integrations</Link>. Until then, copy the text and post it yourself.
      </>
    );
  else if (post.status !== "approved") blocked = "Only approved posts are sent. Set the status to Approved and save first.";
  else if (unsaved) blocked = "Save your changes first, so the text you see is the text that's sent.";

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      {blocked && <Alert type="info" showIcon message={blocked} />}
      {!blocked && !active && (
        <>
          <Typography.Text type="secondary">
            Goes to your own LinkedIn profile through LinkedIn&apos;s official API, exactly as saved. Your computer must be on with ConnectIQ running at that time.
          </Typography.Text>
          <Space wrap>
            <DatePicker
              showTime={{ format: "HH:mm", minuteStep: 5 }}
              format="ddd, D MMM YYYY, HH:mm"
              value={at}
              onChange={setAt}
              disabledDate={(d) => d.isBefore(dayjs().startOf("day"))}
              placeholder="Pick a day and time"
              style={{ width: 240 }}
            />
            <Button type="primary" disabled={!at} loading={send.isPending} onClick={() => send.mutate(at)}>
              Schedule
            </Button>
            <Popconfirm title="Publish this post on LinkedIn now?" description="It becomes public on your profile." okText="Publish now" onConfirm={() => send.mutate(null)}>
              <Button loading={send.isPending}>Publish now</Button>
            </Popconfirm>
          </Space>
        </>
      )}
      {runs.data.length > 0
        ? runs.data.map((p) => <PublicationRow key={p.id} publication={p} />)
        : !blocked && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Not sent to LinkedIn yet" />}
    </Space>
  );
}
