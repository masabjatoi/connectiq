import { DeleteOutlined, EditOutlined, PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Collapse, Empty, Input, Popconfirm, Space, Table, Tag, Typography } from "antd";
import { useMemo, useState } from "react";

import { ApiError, api } from "../../api/client";
import type { Category, Job, Rule, RuleInput, TitleCount } from "../../api/types";
import { RuleEditor, describeRule } from "./RuleEditor";

interface Props {
  job: Job;
  categories: Category[];
  levels: Category[];
  onShowTitle: (title: string) => void;
}

type Editing = (Partial<RuleInput> & { id?: string }) | null;

function message(e: unknown): string {
  return e instanceof ApiError ? e.message : "Something went wrong.";
}

export function RulesTab({ job, categories, levels, onShowTitle }: Props) {
  const queryClient = useQueryClient();
  const { message: toast } = AntApp.useApp();
  const [editing, setEditing] = useState<Editing>(null);
  const [session, setSession] = useState(0); // a fresh editor (and preview) each time it opens
  const edit = (rule: Editing) => {
    setSession((n) => n + 1);
    setEditing(rule);
  };
  const labels = useMemo(() => Object.fromEntries([...categories, ...levels].map((c) => [c.key, c.label])), [categories, levels]);

  const rules = useQuery({ queryKey: ["rules"], queryFn: api.rules });
  const titles = useQuery({ queryKey: ["unmatched", job.id, job.rules_version], queryFn: () => api.unmatchedTitles(job.id) });

  // Every change re-classifies all results in the background; the job shows "applying" until it's done.
  const changed = () => {
    void queryClient.invalidateQueries({ queryKey: ["rules"] });
    void queryClient.invalidateQueries({ queryKey: ["categories"] });
    void queryClient.invalidateQueries({ queryKey: ["job"] });
  };
  const saveRule = useMutation({
    mutationFn: ({ rule, id }: { rule: RuleInput; id?: string }) => (id ? api.updateRule(id, rule) : api.createRule(rule)),
    onSuccess: (_, { id }) => {
      setEditing(null);
      toast.success(id ? "Rule saved. Applying it to all your files..." : "Rule created. Applying it to all your files...");
      changed();
    },
  });
  const deleteRule = useMutation({
    mutationFn: (id: string) => api.deleteRule(id),
    onSuccess: () => {
      toast.success("Rule deleted.");
      changed();
    },
    onError: (e) => toast.error(message(e)),
  });

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
        Your rules extend the built-in ones and apply to every file you have uploaded and every file you upload later, so a title is
        handled the same way wherever it appears. A category you set for one person (the pencil on the Connections tab) still wins
        over any rule.
      </Typography.Paragraph>
      {!job.rules_current && <Alert type="info" showIcon message="Applying your latest rules to all your files..." />}

      <section>
        <Space style={{ width: "100%", justifyContent: "space-between", marginBottom: 8 }}>
          <Typography.Title level={5} style={{ margin: 0 }}>
            Your rules
          </Typography.Title>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => edit({})}>
            New rule
          </Button>
        </Space>
        {rules.isError && <Alert type="error" showIcon message={message(rules.error)} />}
        <Table<Rule>
          rowKey="id"
          size="small"
          loading={rules.isFetching}
          dataSource={rules.data ?? []}
          pagination={{ pageSize: 10, hideOnSinglePage: true }}
          locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No rules yet. Start from an unrecognised title below." /> }}
          columns={[
            { title: "Rule", key: "rule", render: (_: unknown, r) => describeRule(r, labels) },
            {
              title: "",
              key: "actions",
              width: 110,
              render: (_: unknown, r) => (
                <Space>
                  <Button size="small" icon={<EditOutlined />} aria-label="Edit rule" onClick={() => edit(r)} />
                  <Popconfirm title="Delete this rule?" description="Your files are re-classified without it." onConfirm={() => deleteRule.mutate(r.id)}>
                    <Button size="small" danger icon={<DeleteOutlined />} aria-label="Delete rule" />
                  </Popconfirm>
                </Space>
              ),
            },
          ]}
        />
      </section>

      <CategoriesSection categories={categories} onChanged={changed} />

      <section>
        <Typography.Title level={5}>Unrecognised titles</Typography.Title>
        {titles.data && (
          <Typography.Paragraph type="secondary">
            {titles.data.connections === 0
              ? "Every job title in this file matched a rule."
              : `The rules put ${titles.data.connections.toLocaleString()} connections (${titles.data.titles.toLocaleString()} different titles) in "Other". Make a rule from a title and it covers everyone with that title, now and in future uploads.`}
          </Typography.Paragraph>
        )}
        <Table<TitleCount>
          rowKey="title"
          size="small"
          loading={titles.isFetching}
          dataSource={titles.data?.items ?? []}
          pagination={{ pageSize: 10, showSizeChanger: false }}
          columns={[
            { title: "Job title", dataIndex: "title" },
            { title: "People", dataIndex: "count", width: 80, align: "right", render: (n: number) => n.toLocaleString() },
            {
              title: "",
              key: "actions",
              width: 220,
              render: (_: unknown, r) => (
                <Space>
                  <Button size="small" onClick={() => onShowTitle(r.title)}>
                    Show people
                  </Button>
                  <Button size="small" type="primary" ghost onClick={() => edit({ kind: "category", match: "exact", phrase: r.title })}>
                    Make a rule
                  </Button>
                </Space>
              ),
            },
          ]}
        />
      </section>

      <BuiltinRulesSection />

      <RuleEditor
        key={session}
        open={editing !== null}
        initial={editing ?? {}}
        categories={categories}
        levels={levels}
        jobId={job.id}
        saving={saveRule.isPending}
        error={saveRule.error ? message(saveRule.error) : null}
        onSave={(rule, id) => saveRule.mutate({ rule, id })}
        onClose={() => {
          setEditing(null);
          saveRule.reset();
        }}
      />
    </Space>
  );
}

function CategoriesSection({ categories, onChanged }: { categories: Category[]; onChanged: () => void }) {
  const { message: toast } = AntApp.useApp();
  const [label, setLabel] = useState("");
  const [renaming, setRenaming] = useState<{ key: string; label: string } | null>(null);
  const own = categories.filter((c) => c.custom);

  const create = useMutation({
    mutationFn: (text: string) => api.createCategory(text),
    onSuccess: (c) => {
      setLabel("");
      toast.success(`"${c.label}" created. Use it in a rule or on a person.`);
      onChanged();
    },
    onError: (e) => toast.error(message(e)),
  });
  const rename = useMutation({
    mutationFn: ({ key, text }: { key: string; text: string }) => api.renameCategory(key, text),
    onSuccess: () => {
      setRenaming(null);
      onChanged();
    },
    onError: (e) => toast.error(message(e)),
  });
  const remove = useMutation({
    mutationFn: (key: string) => api.deleteCategory(key),
    onSuccess: () => {
      toast.success("Category deleted from your rules and results.");
      onChanged();
    },
    onError: (e) => toast.error(message(e)),
  });

  return (
    <section>
      <Typography.Title level={5}>Your categories</Typography.Title>
      <Typography.Paragraph type="secondary">
        Add groups of your own, such as Investors or Alumni. They work like the built-in categories: in rules, on people, in filters,
        counts, charts and the CSV.
      </Typography.Paragraph>
      <Space wrap style={{ marginBottom: 8 }}>
        {own.map((c) =>
          renaming?.key === c.key ? (
            <Input.Search
              key={c.key}
              size="small"
              autoFocus
              maxLength={40}
              defaultValue={c.label}
              enterButton="Save"
              loading={rename.isPending}
              onSearch={(text) => (text.trim() ? rename.mutate({ key: c.key, text }) : setRenaming(null))}
              onKeyDown={(e) => e.key === "Escape" && setRenaming(null)}
              style={{ width: 240 }}
            />
          ) : (
            <Tag key={c.key} color="geekblue" style={{ padding: "2px 8px" }}>
              {c.label}{" "}
              <EditOutlined aria-label={`Rename ${c.label}`} style={{ cursor: "pointer" }} onClick={() => setRenaming({ key: c.key, label: c.label })} />{" "}
              <Popconfirm
                title={`Delete "${c.label}"?`}
                description="It's removed from your rules, from people you gave it to, and from all results."
                onConfirm={() => remove.mutate(c.key)}
              >
                <DeleteOutlined aria-label={`Delete ${c.label}`} style={{ cursor: "pointer" }} />
              </Popconfirm>
            </Tag>
          ),
        )}
      </Space>
      <Input.Search
        style={{ maxWidth: 360 }}
        maxLength={40}
        placeholder="New category name"
        enterButton="Add category"
        value={label}
        loading={create.isPending}
        onChange={(e) => setLabel(e.target.value)}
        onSearch={(text) => text.trim() && create.mutate(text.trim())}
        aria-label="New category name"
      />
    </section>
  );
}

function BuiltinRulesSection() {
  const [open, setOpen] = useState(false);
  const builtin = useQuery({ queryKey: ["builtin-rules"], queryFn: api.builtinRules, enabled: open, staleTime: Infinity });
  return (
    <Collapse
      onChange={(keys) => setOpen((Array.isArray(keys) ? keys : [keys]).length > 0)}
      items={[
        {
          key: "builtin",
          label: "Built-in rules (read-only)",
          children: builtin.data ? (
            <Space direction="vertical" style={{ width: "100%" }}>
              <Typography.Text type="secondary">
                Version {builtin.data.version}. Words match whole words in the current roles of a title. Your rules add to these.
              </Typography.Text>
              <Table
                size="small"
                rowKey="key"
                pagination={false}
                dataSource={builtin.data.categories}
                columns={[
                  { title: "Category", dataIndex: "label", width: 180 },
                  { title: "Title contains", dataIndex: "phrases", render: (p: string[]) => p.join(", ") },
                  {
                    title: "Except",
                    key: "except",
                    width: 260,
                    render: (_: unknown, r) =>
                      [...r.not_when, ...r.only_at_start.map((w) => `"${w}" only at the start`)].join(", "),
                  },
                ]}
              />
              <Table
                size="small"
                rowKey="key"
                pagination={false}
                dataSource={builtin.data.seniority}
                columns={[
                  { title: "Seniority", dataIndex: "label", width: 180 },
                  { title: "Title contains", dataIndex: "phrases", render: (p: string[]) => p.join(", ") },
                  { title: "Except", dataIndex: "not_when", width: 260, render: (p: string[]) => p.join(", ") },
                ]}
              />
              <Typography.Text type="secondary">
                Founder and C-level always mean VP / C-level / Founder. A title with no level word is "Mid-level or unclear". Abbreviations
                read as words:{" "}
                {Object.entries(builtin.data.abbreviations)
                  .map(([a, w]) => `${a} = ${w}`)
                  .join(", ")}
                .
              </Typography.Text>
            </Space>
          ) : (
            <Typography.Text type="secondary">Loading...</Typography.Text>
          ),
        },
      ]}
    />
  );
}
