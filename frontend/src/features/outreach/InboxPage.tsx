import { ArrowLeftOutlined, LinkOutlined, PlusOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Empty, Input, Pagination, Segmented, Skeleton, Space, Typography } from "antd";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { api } from "../../api/client";
import type { InboxShow } from "../../api/types";
import { PageHeader } from "../../components/PageHeader";
import { showDate } from "../../lib/dates";
import { LogMessageForm } from "../activity/LogMessageForm";
import { Bubble } from "../archive/Bubble";

const SHOWS: { key: InboxShow; label: string }[] = [
  { key: "all", label: "All" },
  { key: "theirs", label: "They wrote last" },
  { key: "yours", label: "You wrote last" },
  { key: "never_answered", label: "Never answered" },
];
const PAGE_SIZE = 30;

function Thread({ id, onBack }: { id: string; onBack: () => void }) {
  const thread = useQuery({ queryKey: ["inbox", "one", id], queryFn: () => api.inboxThread(id) });
  const [logging, setLogging] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const loaded = thread.data?.messages.length;
  useEffect(() => {
    // Open at the latest message, without moving the page around it.
    const box = end.current?.parentElement;
    if (box) box.scrollTop = box.scrollHeight;
  }, [id, loaded]);
  if (thread.isError) return <Alert type="error" showIcon message="This conversation couldn't be loaded." />;
  if (!thread.data) return <Skeleton active style={{ padding: 16 }} />;
  const t = thread.data;
  return (
    <>
      <div className="thread-head">
        <Button className="thread-back" type="text" icon={<ArrowLeftOutlined />} aria-label="Back to the list" onClick={onBack} />
        <div className="thread-who">
          <div className="thread-name">{t.contact_id ? <Link to={`/connections/${t.contact_id}`}>{t.name}</Link> : t.name}</div>
          {t.headline && <div className="thread-sub">{t.headline}</div>}
        </div>
        <Space wrap>
          {t.contact_id && (
            <Button size="small" icon={<PlusOutlined />} onClick={() => setLogging(true)}>
              Log a message
            </Button>
          )}
          {t.linkedin_url && (
            <Button size="small" icon={<LinkOutlined />} href={t.linkedin_url} target="_blank" rel="noreferrer">
              Open on LinkedIn
            </Button>
          )}
        </Space>
      </div>
      <div className="thread-messages">
        {t.messages.map((m) => (
          <Bubble key={m.id} m={{ ...m, sender_name: m.sender, sent_at: m.at }} note={m.source === "outreach" ? "logged in ConnectIQ" : undefined} />
        ))}
        <div ref={end} />
      </div>
      <div className="thread-foot">
        {t.last_direction === "inbound" ? "They wrote last. If it needs an answer, it's your turn." : "You wrote last. Write again only if you have a real reason."}
        {t.outreach_id && (
          <>
            {" "}
            <Link to={`/outreach?tab=outreach&open=${t.outreach_id}`}>Open the outreach</Link>
          </>
        )}
      </div>
      {t.contact_id && <LogMessageForm open={logging} onClose={() => setLogging(false)} contact={{ id: t.contact_id, name: t.name }} />}
    </>
  );
}

/** Your real conversations: the list on the left, the open one on the right. */
export function InboxPage() {
  const [params, setParams] = useSearchParams();
  const asked = params.get("show");
  const show = SHOWS.find((s) => s.key === asked)?.key ?? "all";
  const chat = params.get("chat");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const list = useQuery({
    queryKey: ["inbox", "list", show, q, page],
    queryFn: () => api.inbox({ show, q: q || undefined, page, page_size: PAGE_SIZE }),
    placeholderData: (prev) => prev,
  });
  const change = (values: Record<string, string | null>) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(values)) {
          if (v) next.set(k, v);
          else next.delete(k);
        }
        return next;
      },
      { replace: true },
    );
  const counts = list.data?.counts;
  return (
    <div className="page-stack">
      <PageHeader path="/inbox" />
      <Space wrap>
        <Segmented
          value={show}
          onChange={(v) => {
            change({ show: v === "all" ? null : v, chat: null });
            setPage(1);
          }}
          options={SHOWS.map((s) => ({
            value: s.key,
            label: (
              <span>
                {s.label} <span className="muted-count">{counts ? (counts[s.key] ?? 0).toLocaleString() : ""}</span>
              </span>
            ),
          }))}
        />
        <Input.Search
          placeholder="Search names, companies and messages"
          allowClear
          style={{ width: 320, maxWidth: "100%" }}
          onSearch={(v) => {
            setQ(v.trim());
            setPage(1);
          }}
        />
      </Space>
      {list.isError ? (
        <Alert type="error" showIcon message="Your conversations couldn't be loaded." description={list.error.message} />
      ) : !list.data ? (
        <Skeleton active />
      ) : list.data.total === 0 && show === "all" && !q ? (
        <Empty
          description={
            <span>
              No conversations yet. <Link to="/settings?tab=imports&import=archive">Import your LinkedIn archive</Link> to see your chats here.
            </span>
          }
        />
      ) : (
        <div className={`inbox${chat ? " has-open" : ""}`}>
          <div className="inbox-list">
            {list.data.items.length === 0 && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No conversations match." />}
            {list.data.items.map((t) => (
              <button key={t.key} type="button" className={`inbox-row${t.key === chat ? " is-open" : ""}`} aria-current={t.key === chat} onClick={() => change({ chat: t.key })}>
                <span className="inbox-row-top">
                  <span className="inbox-name">{t.name}</span>
                  <span className="inbox-date">{showDate(t.last_at)}</span>
                </span>
                {t.headline && <span className="inbox-sub">{t.headline}</span>}
                <span className="inbox-snippet">
                  {t.last_direction === "outbound" ? "You: " : ""}
                  {t.snippet || "(no text)"}
                </span>
              </button>
            ))}
            <Pagination
              className="inbox-pages"
              size="small"
              simple
              current={page}
              pageSize={PAGE_SIZE}
              total={list.data.total}
              hideOnSinglePage
              showSizeChanger={false}
              onChange={setPage}
            />
          </div>
          <div className="inbox-thread">
            {chat ? (
              <Thread key={chat} id={chat} onBack={() => change({ chat: null })} />
            ) : (
              <Typography.Text type="secondary" className="inbox-none">
                Choose a conversation to read it.
              </Typography.Text>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
