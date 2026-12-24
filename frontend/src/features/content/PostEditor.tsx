import { CheckOutlined, CopyOutlined, DeleteOutlined, HistoryOutlined, SendOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App as AntApp,
  Button,
  Col,
  DatePicker,
  Drawer,
  Empty,
  Form,
  Input,
  Popconfirm,
  Row,
  Select,
  Space,
  Tabs,
  Tag,
  Timeline,
  Typography,
} from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useEffect, useRef, useState } from "react";

import { ApiError, api } from "../../api/client";
import type { ContentOptions, ContentPostDetail, ContentPostInput, ContentRevision, ContentSuggestion, PostStatus } from "../../api/types";
import { localDate } from "../../lib/dates";
import { PublishPanel } from "../integrations/PublishPanel";
import { StatusDot } from "./status";

export type EditorTarget = { id: string } | { newOn: string | null };

interface FormValues {
  title: string;
  body?: string;
  category?: string | null;
  status: PostStatus;
  planned_for?: Dayjs | null;
  notes?: string;
  published_url?: string;
}

const NEEDS_DATE: PostStatus[] = ["planned", "approved"];
const PRESETS = ["Shorter", "Stronger opening", "Clearer and easier to read", "Fix grammar and spelling", "More personal", "Add a question at the end"];

function toForm(p: ContentPostDetail): FormValues {
  return {
    title: p.title,
    body: p.body ?? "",
    category: p.category,
    status: p.status,
    planned_for: p.planned_for ? dayjs(p.planned_for) : null,
    notes: p.notes ?? "",
    published_url: p.published_url ?? "",
  };
}

function toInput(v: FormValues): ContentPostInput {
  return {
    title: v.title,
    body: v.body ?? null,
    category: v.category ?? null,
    status: v.status,
    planned_for: v.planned_for ? v.planned_for.format("YYYY-MM-DD") : null,
    notes: v.notes ?? null,
    published_url: v.status === "published" ? v.published_url || null : undefined,
  };
}

function revisionLabel(r: ContentRevision, options?: ContentOptions): string {
  const status = (k: string | null) => options?.statuses.find((s) => s.key === k)?.label ?? k ?? "";
  switch (r.kind) {
    case "created":
      return `Created as ${status(r.to_status).toLowerCase()}`;
    case "edited":
      return "Text edited";
    case "assistant":
      return "Kept the assistant's version";
    case "restored":
      return r.note ?? "Restored an earlier version";
    case "status":
      return `${status(r.from_status)} → ${status(r.to_status)}`;
  }
}

export function PostEditor({ target, options, onClose }: { target: EditorTarget | null; options?: ContentOptions; onClose: () => void }) {
  const today = localDate();
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [form] = Form.useForm<FormValues>();
  const [tab, setTab] = useState("write");
  const [instruction, setInstruction] = useState("");
  const [suggestion, setSuggestion] = useState<ContentSuggestion | null>(null);
  const [createdId, setCreatedId] = useState<string | null>(null);
  const id = target && "id" in target ? target.id : createdId;
  const open = target !== null;

  const post = useQuery({ queryKey: ["content-post", id], queryFn: () => api.contentPost(id!, today), enabled: open && !!id });
  const assist = useQuery({ queryKey: ["assist-status"], queryFn: api.assistStatus, staleTime: 60_000, enabled: open });

  // Fill the form when the drawer opens on a post, or on a new one (with the day you clicked, if any).
  const loadedKey = post.data ? `${post.data.id}:${post.data.revision}:${post.data.status}` : null;
  // Text you're typing is never replaced: a change made elsewhere (another tab, or publishing) only says so.
  const typing = useRef(false);
  useEffect(() => {
    if (!open) return;
    if (post.data && typing.current) message.warning("This post was changed elsewhere. Your unsaved text is still here; saving it makes a new version.");
    else if (post.data) form.setFieldsValue(toForm(post.data));
    else if (target && "newOn" in target && !createdId) {
      form.resetFields();
      form.setFieldsValue({ status: target.newOn ? "planned" : "idea", planned_for: target.newOn ? dayjs(target.newOn) : null });
    }
  }, [open, loadedKey]);

  useEffect(() => {
    if (!open) {
      typing.current = false;
      setTab("write");
      setSuggestion(null);
      setInstruction("");
      setCreatedId(null);
    }
  }, [open]);

  const refresh = (detail?: ContentPostDetail) => {
    typing.current = false; // your own save, or a version you chose
    if (detail) queryClient.setQueryData(["content-post", detail.id], detail);
    void queryClient.invalidateQueries({ queryKey: ["content"] });
  };
  const fail = (e: Error) => message.error(e instanceof ApiError ? e.message : "That didn't save. Try again.");

  const save = useMutation({
    mutationFn: (input: ContentPostInput) => (id ? api.updateContentPost(id, today, input) : api.createContentPost(today, input)),
    onSuccess: (detail) => {
      if (!id) setCreatedId(detail.id);
      refresh(detail);
      message.success(id ? "Saved" : "Post created");
    },
    onError: fail,
  });
  const keep = useMutation({
    mutationFn: (text: string) => api.updateContentPost(id!, today, { body: text, source: "assistant" }),
    onSuccess: (detail) => {
      refresh(detail);
      setSuggestion(null);
      setTab("write");
      message.success("Saved the new version. The old one is in History.");
    },
    onError: fail,
  });
  const restore = useMutation({
    mutationFn: (revisionId: string) => api.restoreContentPost(id!, revisionId, today),
    onSuccess: (detail) => {
      refresh(detail);
      setTab("write");
      message.success("Restored as a new version");
    },
    onError: fail,
  });
  const improve = useMutation({
    mutationFn: (ask: string) => api.improveContentPost(id!, ask || null),
    onSuccess: setSuggestion,
    onError: (e: Error) =>
      message.error(e instanceof ApiError && e.code === "assist.off" ? "The AI assistant is off. Turn it on in Settings." : e instanceof ApiError ? e.message : "No suggestion this time. Try again."),
  });
  const remove = useMutation({
    mutationFn: () => api.deleteContentPost(id!),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["content"] });
      message.success("Post deleted");
      onClose();
    },
    onError: fail,
  });

  const status = Form.useWatch("status", form);
  const body = Form.useWatch("body", form) ?? "";
  const limit = options?.limit ?? 3000;
  const dirty = post.data ? (post.data.body ?? "") !== body : false;

  const copy = async () => {
    await navigator.clipboard.writeText(body);
    message.success("Copied. Paste it into LinkedIn.");
  };
  const markPublished = () => save.mutate({ ...toInput(form.getFieldsValue(true)), status: "published" });

  const history = post.data?.history ?? [];
  const write = (
    <Form form={form} layout="vertical" requiredMark={false} onValuesChange={() => (typing.current = true)} onFinish={(v) => save.mutate(toInput(v))} initialValues={{ status: "idea" }}>
      <Form.Item name="title" label="Topic or working title" extra="Only for you; it isn't posted." rules={[{ required: true, message: "Give the post a topic" }, { max: 300 }]}>
        <Input placeholder="For example: what I learned moving to remote work" />
      </Form.Item>
      <Form.Item
        name="body"
        label={
          <Space size={8}>
            <span>Post text</span>
            <Typography.Text type={body.length > limit ? "danger" : "secondary"} className="muted-count">
              {body.length.toLocaleString()} / {limit.toLocaleString()}
            </Typography.Text>
          </Space>
        }
        extra={body.length > limit ? `LinkedIn allows ${limit.toLocaleString()} characters. Shorten it before you post.` : undefined}
      >
        <Input.TextArea autoSize={{ minRows: 8, maxRows: 24 }} placeholder="Write the post as it should appear on LinkedIn" />
      </Form.Item>
      <Row gutter={12}>
        <Col xs={24} sm={12}>
          <Form.Item name="status" label="Status">
            <Select options={(options?.statuses ?? []).map((s) => ({ value: s.key, label: <span><StatusDot status={s.key} />{s.label}</span> }))} />
          </Form.Item>
        </Col>
        <Col xs={24} sm={12}>
          <Form.Item
            name="planned_for"
            label="Post on"
            rules={[{ validator: (_, v) => (NEEDS_DATE.includes(status) && !v ? Promise.reject(new Error("Pick the day to post it")) : Promise.resolve()) }]}
          >
            <DatePicker style={{ width: "100%" }} format="ddd, D MMM YYYY" placeholder="Not scheduled" />
          </Form.Item>
        </Col>
        <Col xs={24} sm={12}>
          <Form.Item name="category" label="Category">
            <Select allowClear placeholder="No category" options={(options?.categories ?? []).map((c) => ({ value: c.key, label: c.label }))} />
          </Form.Item>
        </Col>
        {status === "published" && (
          <Col xs={24} sm={12}>
            <Form.Item name="published_url" label="Link to the post on LinkedIn" rules={[{ type: "url", message: "Paste the full link" }]}>
              <Input placeholder="https://www.linkedin.com/posts/..." />
            </Form.Item>
          </Col>
        )}
      </Row>
      <Form.Item name="notes" label="Notes" extra="Ideas, sources, feedback. Never posted.">
        <Input.TextArea autoSize={{ minRows: 2, maxRows: 8 }} />
      </Form.Item>
      <Space wrap style={{ width: "100%", justifyContent: "space-between" }}>
        <Space wrap>
          <Button type="primary" htmlType="submit" loading={save.isPending}>
            {id ? "Save" : "Create post"}
          </Button>
          {id && body && (
            <Button icon={<CopyOutlined />} onClick={() => void copy()}>
              Copy text
            </Button>
          )}
          {id && status !== "published" && status !== "archived" && body && (
            <Popconfirm title="Mark as published?" description="Do this after you've posted it on LinkedIn yourself." okText="Mark published" onConfirm={markPublished}>
              <Button icon={<SendOutlined />}>Mark as published</Button>
            </Popconfirm>
          )}
        </Space>
        {id && (
          <Popconfirm title="Delete this post and its history?" description="This can't be undone. Archive it instead to keep it." okText="Delete" okButtonProps={{ danger: true }} onConfirm={() => remove.mutate()}>
            <Button danger type="text" icon={<DeleteOutlined />}>
              Delete
            </Button>
          </Popconfirm>
        )}
      </Space>
    </Form>
  );

  const improveTab = !id ? (
    <Empty description="Create the post first, then ask for suggestions." />
  ) : !post.data?.body ? (
    <Empty description="Write the post (even roughly) first, then ask for a better version." />
  ) : (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      {assist.data && !assist.data.chat && <Alert type="info" showIcon message="The AI assistant is off" description="Turn it on in Settings to get suggestions. Everything else works without it." />}
      {dirty && <Alert type="warning" showIcon message="You have unsaved changes. Suggestions use the last saved text." />}
      <Typography.Text type="secondary">
        The assistant suggests a version of your saved text. It keeps your facts and voice, and nothing changes until you choose “Use this version”.
      </Typography.Text>
      <Space wrap size={[8, 8]}>
        {PRESETS.map((p) => (
          <Tag.CheckableTag key={p} checked={instruction === p} onChange={() => setInstruction(instruction === p ? "" : p)}>
            {p}
          </Tag.CheckableTag>
        ))}
      </Space>
      <Space.Compact style={{ width: "100%" }}>
        <Input placeholder="Or say what you want, for example: make it about remote teams" value={instruction} onChange={(e) => setInstruction(e.target.value)} maxLength={500} />
        <Button type="primary" loading={improve.isPending} onClick={() => improve.mutate(instruction.trim())}>
          Suggest
        </Button>
      </Space.Compact>
      {suggestion && (
        <Row gutter={[12, 12]}>
          <Col xs={24} md={12}>
            <div className="compare-pane">
              <div className="compare-label">Saved (version {suggestion.based_on_revision})</div>
              <div className="compare-text">{suggestion.original}</div>
            </div>
          </Col>
          <Col xs={24} md={12}>
            <div className="compare-pane is-new">
              <div className="compare-label">
                Suggested <span className="muted-count">{suggestion.characters.toLocaleString()} characters</span>
              </div>
              <div className="compare-text">{suggestion.suggestion}</div>
            </div>
          </Col>
          <Col span={24}>
            <Space>
              <Button type="primary" icon={<CheckOutlined />} loading={keep.isPending} disabled={post.data.revision !== suggestion.based_on_revision} onClick={() => keep.mutate(suggestion.suggestion)}>
                Use this version
              </Button>
              <Button onClick={() => setSuggestion(null)}>Discard</Button>
              {post.data.revision !== suggestion.based_on_revision && <Typography.Text type="secondary">The post changed since; ask again.</Typography.Text>}
            </Space>
          </Col>
        </Row>
      )}
    </Space>
  );

  const historyTab = (
    <Timeline
      items={history.map((r) => ({
        color: r.kind === "status" ? "gray" : "blue",
        children: (
          <Space direction="vertical" size={2} style={{ width: "100%" }}>
            <Space size={8} wrap>
              <Typography.Text strong>Version {r.number}</Typography.Text>
              <Typography.Text>{revisionLabel(r, options)}</Typography.Text>
              <Typography.Text type="secondary" className="muted-count">
                {dayjs(r.created_at).format("D MMM YYYY, HH:mm")}
              </Typography.Text>
            </Space>
            {r.kind !== "status" && r.note && r.kind !== "restored" && <Typography.Text type="secondary">{r.note}</Typography.Text>}
            {r.kind !== "status" && r.number !== post.data?.revision && (r.body ?? "") !== (post.data?.body ?? "") && (
              <details className="revision-text">
                <summary>Show this text</summary>
                <div className="compare-text">{r.body || "(no text)"}</div>
                <Popconfirm title="Bring this text back?" description="It becomes a new version; nothing is lost." onConfirm={() => restore.mutate(r.id)}>
                  <Button size="small" icon={<HistoryOutlined />} loading={restore.isPending}>
                    Restore this version
                  </Button>
                </Popconfirm>
              </details>
            )}
          </Space>
        ),
      }))}
    />
  );

  return (
    <Drawer
      open={open}
      onClose={onClose}
      width={Math.min(760, window.innerWidth)}
      title={id ? post.data?.title ?? "Post" : "New post"}
      extra={post.data && <span><StatusDot status={post.data.status} />{post.data.status_label}</span>}
      destroyOnClose
    >
      {post.isError ? (
        <Alert type="error" showIcon message="This post couldn't be loaded." />
      ) : (
        <Tabs
          activeKey={tab}
          onChange={setTab}
          items={[
            { key: "write", label: "Write", children: write },
            { key: "improve", label: "Improve with AI", children: improveTab },
            { key: "publish", label: "Publish", children: post.data ? <PublishPanel post={post.data} unsaved={dirty} /> : <Empty description="Create the post first" /> },
            { key: "history", label: `History${history.length ? ` (${history.length})` : ""}`, children: id ? historyTab : <Empty description="No history yet" /> },
          ]}
        />
      )}
    </Drawer>
  );
}
