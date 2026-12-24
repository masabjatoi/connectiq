import { PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Empty, Input, Pagination, Segmented, Skeleton, Space } from "antd";
import { useEffect, useRef, useState } from "react";

import { api } from "../../api/client";
import type { SavedItem, SavedItemQuery } from "../../api/types";
import { PageHeader } from "../../components/PageHeader";
import { count } from "../../lib/plural";
import { PostCard } from "./PostCard";
import { SavedItemModal } from "./SavedItemModal";
import { TrackOpportunityModal } from "./TrackOpportunityModal";

const SHOWS: { value: string; label: string; query: SavedItemQuery }[] = [
  { value: "all", label: "Everything", query: {} },
  { value: "posts", label: "Posts", query: { kind: "post" } },
  { value: "hiring", label: "Hiring", query: { hiring: true } },
  { value: "research", label: "Research", query: { kind: "research" } },
  { value: "notes", label: "Notes", query: { kind: "note" } },
];
const PAGE_SIZE = 10;

/** Posts LinkedIn's export gave only as links: offer to fetch what they say, and show when that's running. */
function FillIn() {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const status = useQuery({ queryKey: ["saved-posts-status"], queryFn: api.savedPostsStatus, refetchInterval: (q) => (q.state.data?.run_id ? 5000 : false) });
  const collect = useMutation({
    mutationFn: api.collectSavedPosts,
    onSuccess: (s) => queryClient.setQueryData(["saved-posts-status"], s),
    onError: (e) => message.error(e.message),
  });
  const running = !!status.data?.run_id;
  const missing = status.data?.missing;
  const before = useRef(missing);
  useEffect(() => {
    if (before.current !== undefined && before.current !== missing) void queryClient.invalidateQueries({ queryKey: ["saved-items"] });
    before.current = missing;
  }, [missing, queryClient]);
  if (!status.data || (!missing && !running)) return null;
  if (running) return <Alert type="info" showIcon message={`Getting the text and pictures of your saved posts. ${count(missing ?? 0, "post")} to go.`} />;
  return (
    <Alert
      type="info"
      showIcon
      message={`${count(missing ?? 0, "saved post")} ${missing === 1 ? "has" : "have"} only a link so far`}
      description={
        status.data.ready
          ? "ConnectIQ can get their text, author and pictures through Bright Data, which uses a little of your credit. Only the links are sent."
          : "To see their text and pictures here, add a Bright Data API key to ConnectIQ's .env file."
      }
      action={
        status.data.ready && (
          <Button size="small" loading={collect.isPending} onClick={() => collect.mutate()}>
            Fill them in
          </Button>
        )
      }
    />
  );
}

export function SavedPostsPage() {
  const [show, setShow] = useState("all");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<SavedItem | "new" | null>(null);
  const [tracking, setTracking] = useState<SavedItem | null>(null);
  const query = SHOWS.find((s) => s.value === show)?.query ?? {};
  const list = useQuery({
    queryKey: ["saved-items", show, q, page],
    queryFn: () => api.savedItems({ ...query, q: q || undefined, page, page_size: PAGE_SIZE }),
    placeholderData: (prev) => prev,
  });
  const top = useRef<HTMLDivElement>(null);

  return (
    <div className="page-stack" ref={top}>
      <PageHeader
        path="/saved-posts"
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setEditing("new")}>
            Save a link or note
          </Button>
        }
      />
      <FillIn />
      <Space wrap>
        <Segmented
          value={show}
          onChange={(v) => {
            setShow(v);
            setPage(1);
          }}
          options={SHOWS.map(({ value, label }) => ({ value, label }))}
        />
        <Input.Search
          placeholder="Search posts, people and your notes"
          allowClear
          style={{ width: 320, maxWidth: "100%" }}
          onSearch={(v) => {
            setQ(v.trim());
            setPage(1);
          }}
        />
      </Space>

      {list.isError ? (
        <Alert type="error" showIcon message="Saved items couldn't be loaded." description={list.error.message} />
      ) : !list.data ? (
        <Skeleton active avatar />
      ) : list.data.total === 0 ? (
        <Empty
          description={
            show !== "all" || q
              ? "Nothing saved matches."
              : "Nothing saved yet. Save a post with the ConnectIQ extension, add a link here, or import your LinkedIn archive (Settings, Imports)."
          }
        />
      ) : (
        <div className="post-feed">
          {list.data.items.map((it) => (
            <PostCard key={it.id} item={it} onEdit={() => setEditing(it)} onTrack={() => setTracking(it)} />
          ))}
          <Pagination
            current={page}
            pageSize={PAGE_SIZE}
            total={list.data.total}
            showSizeChanger={false}
            hideOnSinglePage
            onChange={(p) => {
              setPage(p);
              top.current?.scrollIntoView();
            }}
          />
        </div>
      )}
      <SavedItemModal item={editing} onClose={() => setEditing(null)} />
      <TrackOpportunityModal item={tracking} onClose={() => setTracking(null)} />
    </div>
  );
}
