import { DeleteOutlined, LinkOutlined, PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Col, Empty, Form, Input, List, Modal, Popconfirm, Row, Select, Space, Switch, Tag, Typography } from "antd";
import dayjs from "dayjs";
import { useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, api } from "../../api/client";
import type { SavedItem, SavedItemInput } from "../../api/types";
import { RecordSelect } from "../../components/RecordSelect";
import { SOURCE_LABEL, labelOf } from "./labels";

export function SavedPostsPage() {
  const [kind, setKind] = useState<string | undefined>();
  const [q, setQ] = useState("");
  const [unread, setUnread] = useState(false);
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<SavedItem | "new" | null>(null);
  const options = useQuery({ queryKey: ["career-options"], queryFn: api.careerOptions, staleTime: Infinity });
  const list = useQuery({
    queryKey: ["saved-items", kind, q, unread, page],
    queryFn: () => api.savedItems({ kind, q: q || undefined, unread, page, page_size: 20 }),
    placeholderData: (prev) => prev,
  });
  const filtered = !!(kind || q || unread);

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} align="start" wrap>
        <div>
          <Typography.Title level={3} style={{ marginBottom: 4 }}>
            Saved posts and research
          </Typography.Title>
          <Typography.Text type="secondary">
            Posts you saved on LinkedIn, articles, research results and notes, each linked to the person, company or opportunity it is about.
          </Typography.Text>
        </div>
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setEditing("new")}>
          Add
        </Button>
      </Space>

      <Space wrap>
        <Input.Search
          placeholder="Search titles, notes and links"
          allowClear
          style={{ width: 320 }}
          onSearch={(v) => {
            setQ(v.trim());
            setPage(1);
          }}
        />
        <Select
          allowClear
          placeholder="Any kind"
          style={{ width: 180 }}
          value={kind}
          onChange={(v) => {
            setKind(v);
            setPage(1);
          }}
          options={(options.data?.item_kinds ?? []).map((k) => ({ value: k.key, label: k.label }))}
        />
        <Space>
          <Switch
            checked={unread}
            onChange={(v) => {
              setUnread(v);
              setPage(1);
            }}
          />
          <Typography.Text>No notes yet</Typography.Text>
        </Space>
      </Space>

      {list.isError ? (
        <Alert type="error" showIcon message="Saved items couldn't be loaded." description={list.error.message} />
      ) : list.data && list.data.total === 0 && !filtered ? (
        <Empty description="Nothing saved yet. Add a link or a note, import your LinkedIn archive from the Dashboard to bring in your saved posts, or research a person from their page." />
      ) : (
        <List
          loading={list.isFetching && !list.data}
          dataSource={list.data?.items ?? []}
          pagination={{ current: page, pageSize: 20, total: list.data?.total ?? 0, showSizeChanger: false, onChange: setPage }}
          renderItem={(it) => (
            <List.Item
              style={{ cursor: "pointer" }}
              onClick={() => setEditing(it)}
              actions={[
                it.url ? (
                  <a key="open" href={it.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>
                    <LinkOutlined /> Open
                  </a>
                ) : null,
              ].filter(Boolean)}
            >
              <List.Item.Meta
                title={
                  <Space size={8} wrap>
                    <Typography.Text strong>{it.title ?? (it.kind === "post" ? "Saved LinkedIn post" : "Untitled")}</Typography.Text>
                    <Tag>{labelOf(options.data?.item_kinds, it.kind)}</Tag>
                  </Space>
                }
                description={
                  <Space direction="vertical" size={4} style={{ width: "100%" }}>
                    {(it.notes || it.summary) && (
                      <Typography.Paragraph ellipsis={{ rows: 2 }} style={{ margin: 0 }}>
                        {it.notes ?? it.summary}
                      </Typography.Paragraph>
                    )}
                    <Typography.Text type="secondary" style={{ fontSize: 12, fontVariantNumeric: "tabular-nums" }}>
                      {[
                        it.saved_at ? dayjs(it.saved_at).format("YYYY-MM-DD") : null,
                        SOURCE_LABEL[it.source],
                        it.contact?.name,
                        it.company?.name,
                        it.opportunity?.name,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </Typography.Text>
                  </Space>
                }
              />
            </List.Item>
          )}
        />
      )}
      <ItemModal item={editing} onClose={() => setEditing(null)} />
    </Space>
  );
}

function ItemModal({ item, onClose }: { item: SavedItem | "new" | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [form] = Form.useForm<SavedItemInput>();
  const options = useQuery({ queryKey: ["career-options"], queryFn: api.careerOptions, staleTime: Infinity });
  const existing = item && item !== "new" ? item : null;
  const refresh = () => {
    for (const key of ["saved-items", "dashboard"]) void queryClient.invalidateQueries({ queryKey: [key] });
  };
  const save = useMutation({
    mutationFn: (v: SavedItemInput) => (existing ? api.updateSavedItem(existing.id, v) : api.createSavedItem(v)),
    onSuccess: () => {
      refresh();
      message.success("Saved");
      onClose();
    },
    onError: (e) => message.error(e instanceof ApiError && e.code === "career.item_exists" ? "You already saved this link." : e.message),
  });
  const remove = useMutation({
    mutationFn: () => api.deleteSavedItem(existing?.id as string),
    onSuccess: () => {
      refresh();
      onClose();
    },
    onError: (e) => message.error(e.message),
  });
  const research = existing?.kind === "research" ? existing.data : null;
  return (
    <Modal
      open={!!item}
      onCancel={onClose}
      width={680}
      destroyOnClose
      title={existing ? "Saved item" : "Add a link or a note"}
      afterOpenChange={(open) => {
        if (!open) return;
        form.setFieldsValue(
          existing
            ? {
                kind: existing.kind,
                title: existing.title,
                url: existing.url,
                author: existing.author,
                summary: existing.summary,
                notes: existing.notes,
                contact_id: existing.contact?.id ?? null,
                company_id: existing.company?.id ?? null,
                opportunity_id: existing.opportunity?.id ?? null,
              }
            : { kind: "post" },
        );
      }}
      footer={
        <Space style={{ width: "100%", justifyContent: "space-between" }}>
          {existing ? (
            <Popconfirm title="Delete this item?" okText="Delete" okButtonProps={{ danger: true }} onConfirm={() => remove.mutate()}>
              <Button danger icon={<DeleteOutlined />}>
                Delete
              </Button>
            </Popconfirm>
          ) : (
            <span />
          )}
          <Space>
            <Button onClick={onClose}>Cancel</Button>
            <Button type="primary" loading={save.isPending} onClick={() => form.submit()}>
              Save
            </Button>
          </Space>
        </Space>
      }
    >
      <Form form={form} layout="vertical" onFinish={(v) => save.mutate(v)} requiredMark={false}>
        <Row gutter={16}>
          <Col span={8}>
            <Form.Item name="kind" label="Kind">
              <Select options={(options.data?.item_kinds ?? []).map((k) => ({ value: k.key, label: k.label }))} />
            </Form.Item>
          </Col>
          <Col span={16}>
            <Form.Item name="url" label="Link" rules={[{ type: "url", message: "Use a full link, starting with https://" }]}>
              <Input placeholder="https://" maxLength={2000} />
            </Form.Item>
          </Col>
          <Col span={16}>
            <Form.Item name="title" label="Title">
              <Input maxLength={300} />
            </Form.Item>
          </Col>
          <Col span={8}>
            <Form.Item name="author" label="Author">
              <Input maxLength={200} />
            </Form.Item>
          </Col>
        </Row>
        <Form.Item name="notes" label="Your notes" extra="What it says, why you kept it, what to do with it">
          <Input.TextArea autoSize={{ minRows: 3, maxRows: 10 }} maxLength={8000} />
        </Form.Item>
        {(existing?.summary || existing?.kind === "research") && (
          <Form.Item name="summary" label={research ? "Research summary" : "Summary"}>
            <Input.TextArea autoSize={{ minRows: 3, maxRows: 12 }} maxLength={8000} />
          </Form.Item>
        )}
        {research?.sources && research.sources.length > 0 && (
          <Form.Item label="Sources the summary cites">
            <ol style={{ margin: 0, paddingInlineStart: 20 }}>
              {research.sources.map((s) => (
                <li key={s.url}>
                  <a href={s.url} target="_blank" rel="noreferrer">
                    {s.title || s.url}
                  </a>{" "}
                  <Typography.Text type="secondary">({s.about})</Typography.Text>
                </li>
              ))}
            </ol>
            {research.queries && (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                Searched: {research.queries.join("; ")}
              </Typography.Text>
            )}
          </Form.Item>
        )}
        <Row gutter={16}>
          <Col span={8}>
            <Form.Item name="contact_id" label="Person">
              <RecordSelect kind="contact" current={existing?.contact} width="100%" />
            </Form.Item>
          </Col>
          <Col span={8}>
            <Form.Item name="company_id" label="Company">
              <RecordSelect kind="company" current={existing?.company} width="100%" />
            </Form.Item>
          </Col>
          <Col span={8}>
            <Form.Item name="opportunity_id" label="Opportunity">
              <RecordSelect kind="opportunity" current={existing?.opportunity} width="100%" />
            </Form.Item>
          </Col>
        </Row>
        {existing?.contact && (
          <Link to={`/connections/${existing.contact.id}`} onClick={onClose}>
            Open {existing.contact.name}
          </Link>
        )}
      </Form>
    </Modal>
  );
}
