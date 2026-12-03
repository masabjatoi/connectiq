import { useQuery } from "@tanstack/react-query";
import { Alert, Descriptions, Form, Input, Modal, Radio, Segmented, Select, Space, Tag, Typography } from "antd";
import { useEffect, useMemo, useState } from "react";

import { api } from "../../api/client";
import type { Category, Classified, MatchType, Rule, RuleInput, RuleKind } from "../../api/types";
import { useDebounced } from "../../lib/useDebounced";

const NOT_TARGETS = new Set(["other", "unknown"]);

interface Props {
  open: boolean;
  /** The rule being edited, or the starting values of a new one. */
  initial: Partial<RuleInput> & { id?: string };
  categories: Category[];
  levels: Category[];
  jobId?: string;
  saving: boolean;
  error?: string | null;
  onSave: (rule: RuleInput, id?: string) => void;
  onClose: () => void;
}

export function emptyRule(partial: Partial<RuleInput> = {}): RuleInput {
  return { kind: "category", match: "contains", phrase: "", add_categories: [], remove_categories: [], level: null, ...partial };
}

export function RuleEditor({ open, initial, categories, levels, jobId, saving, error, onSave, onClose }: Props) {
  const [rule, setRule] = useState<RuleInput>(emptyRule(initial));
  const [testTitle, setTestTitle] = useState("");
  useEffect(() => {
    if (open) {
      setRule(emptyRule(initial));
      setTestTitle(initial.phrase ?? "");
    }
    // Reset only when the dialog opens for a (possibly different) rule.
  }, [open, initial.id, initial.phrase]);

  const targets = categories.filter((c) => !NOT_TARGETS.has(c.key));
  const labels = useMemo(() => Object.fromEntries([...categories, ...levels].map((c) => [c.key, c.label])), [categories, levels]);
  const complete =
    rule.phrase.trim().length > 0 &&
    (rule.kind === "category" ? rule.add_categories.length + rule.remove_categories.length > 0 : !!rule.level);
  const clash = rule.add_categories.some((k) => rule.remove_categories.includes(k));

  const liveTitle = testTitle.trim() || rule.phrase.trim();
  const liveDraft = complete && !clash ? rule : null;
  const title = useDebounced(liveTitle, 350);
  const draft = useDebounced(liveDraft, 350);
  const preview = useQuery({
    queryKey: ["rule-preview", title, draft, jobId],
    queryFn: () => api.previewRule(title, draft ?? undefined, jobId),
    enabled: open && title.length > 0,
  });
  // Only show answers for exactly what is in the form now, never a previous rule's or a half-typed one's.
  const settled = title === liveTitle && JSON.stringify(draft) === JSON.stringify(liveDraft) && !preview.isFetching;
  const result = settled ? preview.data : undefined;

  const show = (c: Classified | null | undefined) =>
    c ? (
      <Space size={[4, 4]} wrap>
        {c.categories.map((k) => (
          <Tag key={k}>{labels[k] ?? k}</Tag>
        ))}
        <Typography.Text type="secondary">· {labels[c.seniority] ?? c.seniority}</Typography.Text>
      </Space>
    ) : (
      "..."
    );

  return (
    <Modal
      open={open}
      width={640}
      title={initial.id ? "Edit rule" : "New rule"}
      okText={initial.id ? "Save rule" : "Create rule"}
      okButtonProps={{ disabled: !complete || clash, loading: saving }}
      onOk={() => onSave({ ...rule, phrase: rule.phrase.trim() }, initial.id)}
      onCancel={onClose}
      destroyOnClose
    >
      <Form layout="vertical" requiredMark={false}>
        <Form.Item label="This rule sets">
          <Segmented
            value={rule.kind}
            onChange={(v) => setRule({ ...rule, kind: v as RuleKind, add_categories: [], remove_categories: [], level: null })}
            options={[
              { label: "Categories", value: "category" },
              { label: "Seniority", value: "seniority" },
            ]}
          />
        </Form.Item>
        <Form.Item label="When the job title">
          <Radio.Group value={rule.match} onChange={(e) => setRule({ ...rule, match: e.target.value as MatchType })}>
            <Radio value="contains">contains these words</Radio>
            <Radio value="exact">is exactly</Radio>
          </Radio.Group>
          <Input
            style={{ marginTop: 8 }}
            maxLength={100}
            placeholder={rule.match === "contains" ? "for example: venture capital" : "for example: Visionary"}
            value={rule.phrase}
            onChange={(e) => setRule({ ...rule, phrase: e.target.value })}
            aria-label="Phrase"
          />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {rule.match === "contains"
              ? "Whole words, in any current role of the title. Case, punctuation and abbreviations like Sr. / Mgr. don't matter; past roles (ex-, former) and the company after \"at\" are ignored."
              : "The whole title, ignoring case, spacing and punctuation."}
          </Typography.Text>
        </Form.Item>
        {rule.kind === "category" ? (
          <>
            <Form.Item label="Add these categories">
              <Select
                mode="multiple"
                optionFilterProp="label"
                allowClear
                placeholder="None"
                value={rule.add_categories}
                options={targets.map((c) => ({ label: c.label, value: c.key }))}
                onChange={(add_categories: string[]) => setRule({ ...rule, add_categories })}
                aria-label="Add these categories"
              />
            </Form.Item>
            <Form.Item label="Remove these categories" help="For a built-in rule that gets it wrong, e.g. remove Consulting from titles with &quot;consultant&quot;.">
              <Select
                mode="multiple"
                optionFilterProp="label"
                allowClear
                placeholder="None"
                value={rule.remove_categories}
                options={targets.map((c) => ({ label: c.label, value: c.key }))}
                onChange={(remove_categories: string[]) => setRule({ ...rule, remove_categories })}
                aria-label="Remove these categories"
              />
            </Form.Item>
            {clash && <Typography.Text type="danger">A category can't be both added and removed.</Typography.Text>}
          </>
        ) : (
          <Form.Item label="Seniority level">
            <Select
              value={rule.level ?? undefined}
              placeholder="Choose a level"
              options={levels.filter((l) => l.key !== "unknown").map((l) => ({ label: l.label, value: l.key }))}
              onChange={(level: string) => setRule({ ...rule, level })}
              aria-label="Seniority level"
            />
          </Form.Item>
        )}

        <Form.Item label="Try it on a title" style={{ marginBottom: 8 }}>
          <Input value={testTitle} placeholder={rule.phrase || "Type a job title"} onChange={(e) => setTestTitle(e.target.value)} aria-label="Try it on a title" />
        </Form.Item>
        {title && (
          <Descriptions size="small" column={1} bordered>
            <Descriptions.Item label="Built-in rules">{show(result?.builtin)}</Descriptions.Item>
            <Descriptions.Item label="With your rules">{show(result?.current)}</Descriptions.Item>
            <Descriptions.Item label="With this rule">
              {draft ? (
                <>
                  {show(result?.with_draft)}
                  {result?.draft_matches_title === false && (
                    <Typography.Text type="warning"> (this rule doesn't match this title)</Typography.Text>
                  )}
                </>
              ) : (
                <Typography.Text type="secondary">Finish the rule to see its effect.</Typography.Text>
              )}
            </Descriptions.Item>
          </Descriptions>
        )}
        {draft && result?.draft_matches_in_job != null && (
          <Typography.Paragraph type="secondary" style={{ marginTop: 8, marginBottom: 0 }}>
            Matches {result.draft_matches_in_job.toLocaleString()} connections in this file. It also applies to your other files
            and to every file you upload later.
          </Typography.Paragraph>
        )}
        {error && <Alert style={{ marginTop: 12 }} type="error" showIcon message={error} />}
      </Form>
    </Modal>
  );
}

export function describeRule(rule: Rule, labels: Record<string, string>): string {
  const when = rule.match === "exact" ? `Title is "${rule.phrase}"` : `Title contains "${rule.phrase}"`;
  if (rule.kind === "seniority") return `${when}: level ${labels[rule.level ?? ""] ?? rule.level}`;
  const parts = [
    rule.add_categories.length ? `add ${rule.add_categories.map((k) => labels[k] ?? k).join(", ")}` : "",
    rule.remove_categories.length ? `remove ${rule.remove_categories.map((k) => labels[k] ?? k).join(", ")}` : "",
  ].filter(Boolean);
  return `${when}: ${parts.join("; ")}`;
}
