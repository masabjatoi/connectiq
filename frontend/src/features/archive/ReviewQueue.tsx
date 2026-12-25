import { LinkOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App as AntApp, Button, Card, Empty, List, Segmented, Select, Space, Tag, Typography } from "antd";
import { useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, api } from "../../api/client";
import type { MatchReview } from "../../api/types";
import { showDate } from "../../lib/dates";

const REASON: Record<MatchReview["reason"], string> = {
  not_a_connection: "Has a profile URL, but isn't in your connections",
  no_profile_url: "No profile URL in the archive",
};

/** Pick one of your contacts by name. */
function ContactPicker({ onPick, disabled }: { onPick: (id: string) => void; disabled?: boolean }) {
  const [q, setQ] = useState("");
  const found = useQuery({
    queryKey: ["contacts", "picker", q],
    queryFn: () => api.contacts({ q, page_size: 10 }),
    enabled: q.trim().length >= 2,
  });
  return (
    <Select
      showSearch
      disabled={disabled}
      placeholder="Search your contacts…"
      style={{ minWidth: 240 }}
      filterOption={false}
      onSearch={setQ}
      loading={found.isFetching}
      notFoundContent={q.trim().length < 2 ? "Type a name" : "No match"}
      options={(found.data?.items ?? []).map((c) => ({
        value: c.id,
        label: [c.full_name, c.company_name].filter(Boolean).join(" · "),
      }))}
      onSelect={(id: string) => onPick(id)}
    />
  );
}

function ReviewItem({ r }: { r: MatchReview }) {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const resolve = useMutation({
    mutationFn: ({ action, contactId }: { action: "link" | "create" | "dismiss"; contactId?: string }) => api.resolveReview(r.id, action, contactId),
    onSuccess: (done) => {
      for (const key of ["match-reviews", "contacts", "contact", "dashboard"]) void queryClient.invalidateQueries({ queryKey: [key] });
      message.success(done.status === "dismissed" ? "Dismissed." : done.status === "created" ? "Contact created and linked." : "Linked.");
    },
    onError: (e) => message.error(e instanceof ApiError ? e.message : "That didn't work."),
  });
  const busy = resolve.isPending;
  return (
    <List.Item>
      <Space direction="vertical" size={4} style={{ width: "100%" }}>
        <Space wrap>
          <Typography.Text strong>{r.display_name ?? "Unknown sender"}</Typography.Text>
          {r.profile_url && (
            <a href={r.profile_url} target="_blank" rel="noreferrer noopener">
              <LinkOutlined /> profile
            </a>
          )}
          <Tag>{REASON[r.reason]}</Tag>
        </Space>
        <Typography.Text type="secondary">
          {r.conversation_title ? `“${r.conversation_title}”, ` : ""}
          {r.conversation_messages} message{r.conversation_messages === 1 ? "" : "s"}
          {r.last_message_at ? `, last ${showDate(r.last_message_at)}` : ""}
        </Typography.Text>
        {r.status === "open" ? (
          <Space wrap>
            {r.candidates.map((c) => (
              <Button key={c.contact_id} size="small" disabled={busy} onClick={() => resolve.mutate({ action: "link", contactId: c.contact_id })}>
                This is {c.full_name} ({c.why})
              </Button>
            ))}
            <ContactPicker disabled={busy} onPick={(id) => resolve.mutate({ action: "link", contactId: id })} />
            {r.reason === "not_a_connection" && (
              <Button size="small" disabled={busy} onClick={() => resolve.mutate({ action: "create" })}>
                Add as a contact
              </Button>
            )}
            <Button size="small" type="text" disabled={busy} onClick={() => resolve.mutate({ action: "dismiss" })}>
              Dismiss
            </Button>
          </Space>
        ) : (
          <Space>
            <Tag color={r.status === "dismissed" ? "default" : "green"}>
              {r.status}
              {r.resolved_by === "auto" ? " automatically (profile URL)" : ""}
            </Tag>
            {r.resolved_contact_id && <Link to={`/connections/${r.resolved_contact_id}`}>Open contact</Link>}
          </Space>
        )}
      </Space>
    </List.Item>
  );
}

/** People from imported conversations who couldn't be linked to a contact by profile URL. You decide each one. */
export function ReviewQueue() {
  const [status, setStatus] = useState<MatchReview["status"]>("open");
  const [page, setPage] = useState(1);
  const reviews = useQuery({ queryKey: ["match-reviews", status, page], queryFn: () => api.matchReviews(status, page) });
  return (
    <Card size="small">
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        <Typography.Paragraph type="secondary" style={{ margin: 0 }}>
          Nobody is linked by name alone. A same-name contact is only a suggestion; link, add, or dismiss each person yourself. When a newer connections export includes someone here by profile URL, they are linked automatically.
        </Typography.Paragraph>
        <Segmented
          value={status}
          onChange={(v) => {
            setStatus(v as MatchReview["status"]);
            setPage(1);
          }}
          options={[
            { value: "open", label: "To review" },
            { value: "linked", label: "Linked" },
            { value: "created", label: "Added" },
            { value: "dismissed", label: "Dismissed" },
          ]}
        />
        <List
          loading={reviews.isFetching}
          dataSource={reviews.data?.items}
          locale={{ emptyText: <Empty description={status === "open" ? "Nothing to review." : "None."} /> }}
          pagination={
            (reviews.data?.total ?? 0) > 25 ? { current: page, pageSize: 25, total: reviews.data?.total, onChange: setPage, showSizeChanger: false } : false
          }
          renderItem={(r) => <ReviewItem key={r.id} r={r} />}
        />
      </Space>
    </Card>
  );
}
