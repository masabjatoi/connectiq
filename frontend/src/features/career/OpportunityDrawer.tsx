import { DeleteOutlined, LinkOutlined, PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App as AntApp,
  Button,
  Col,
  DatePicker,
  Divider,
  Drawer,
  Empty,
  Form,
  Input,
  List,
  Popconfirm,
  Row,
  Select,
  Skeleton,
  Space,
  Tag,
  Typography,
} from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, api } from "../../api/client";
import type { Opportunity, OpportunityInput } from "../../api/types";
import { RecordSelect } from "../../components/RecordSelect";
import { localDate } from "../../lib/dates";
import { STATUS_COLOR } from "../outreach/OutreachDrawer";
import { ARRANGEMENT_LABEL, OUTCOME_LABEL, SOURCE_LABEL } from "./labels";

type FormValues = Omit<OpportunityInput, "discovered_on" | "applied_on" | "deadline" | "next_action_on"> & {
  discovered_on?: Dayjs | null;
  applied_on?: Dayjs | null;
  deadline?: Dayjs | null;
  next_action_on?: Dayjs | null;
};

const DATES = ["discovered_on", "applied_on", "deadline", "next_action_on"] as const;

function toForm(o: Opportunity | undefined): FormValues {
  if (!o) return { kind: "job", work_arrangement: "unknown", status: "saved" };
  const v: FormValues = {
    kind: o.kind,
    title: o.title,
    company_name: o.company_name ?? o.company?.name ?? null,
    contact_id: o.contact?.id ?? null,
    country: o.country,
    work_arrangement: o.work_arrangement,
    source_url: o.source_url,
    status: o.status,
    application_method: o.application_method,
    resume_version_id: o.resume?.id ?? null,
    next_action: o.next_action,
    notes: o.notes,
  };
  for (const d of DATES) v[d] = o[d] ? dayjs(o[d]) : null;
  return v;
}

function toInput(v: FormValues): OpportunityInput {
  const out: OpportunityInput = { ...v } as OpportunityInput;
  for (const d of DATES) out[d] = v[d] ? (v[d] as Dayjs).format("YYYY-MM-DD") : null;
  for (const k of Object.keys(out) as (keyof OpportunityInput)[]) if (out[k] === undefined) delete out[k];
  return out;
}

export function OpportunityDrawer({ id, onClose, onCreated }: { id: string | null; onClose: () => void; onCreated: (id: string) => void }) {
  const today = localDate();
  const isNew = id === "new";
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [form] = Form.useForm<FormValues>();
  const [duplicate, setDuplicate] = useState<string | null>(null);
  const options = useQuery({ queryKey: ["career-options"], queryFn: api.careerOptions, staleTime: Infinity });
  const resumes = useQuery({ queryKey: ["resumes"], queryFn: api.resumes, enabled: !!id });
  const opp = useQuery({ queryKey: ["opportunity", id, today], queryFn: () => api.opportunity(today, id as string), enabled: !!id && !isNew });
  const outreach = useQuery({
    queryKey: ["outreach", "for-opportunity", id],
    queryFn: () => api.outreachList(today, { opportunity_id: id as string, page: 1, page_size: 20 }),
    enabled: !!id && !isNew,
  });

  useEffect(() => {
    setDuplicate(null);
    if (isNew) {
      const preferred = resumes.data?.find((r) => r.is_default);
      form.setFieldsValue({ ...toForm(undefined), title: undefined, resume_version_id: preferred?.id ?? null });
    } else if (opp.data) {
      form.setFieldsValue(toForm(opp.data));
    }
  }, [id, isNew, opp.data, resumes.data, form]);

  const refresh = () => {
    for (const key of ["opportunities", "opportunity", "dashboard", "analytics", "resumes"]) void queryClient.invalidateQueries({ queryKey: [key] });
  };
  const save = useMutation({
    mutationFn: (v: FormValues) => (isNew ? api.createOpportunity(today, toInput(v)) : api.updateOpportunity(today, id as string, toInput(v))),
    onSuccess: (o) => {
      refresh();
      message.success(isNew ? "Opportunity added" : "Saved");
      if (isNew) onCreated(o.id);
    },
    onError: (e) => {
      if (e instanceof ApiError && e.code === "career.duplicate") setDuplicate(String(e.details.opportunity_id ?? ""));
      else message.error(e.message);
    },
  });
  const remove = useMutation({
    mutationFn: () => api.deleteOpportunity(id as string),
    onSuccess: () => {
      refresh();
      message.success("Deleted");
      onClose();
    },
    onError: (e) => message.error(e.message),
  });

  const o = opp.data;
  return (
    <Drawer
      open={!!id}
      onClose={onClose}
      width={720}
      destroyOnClose
      title={isNew ? "New opportunity" : o?.title ?? "Opportunity"}
      extra={
        !isNew &&
        o && (
          <Popconfirm
            title="Delete this opportunity?"
            description="Its interview stages go too. Outreach linked to it is kept."
            okText="Delete"
            okButtonProps={{ danger: true }}
            onConfirm={() => remove.mutate()}
          >
            <Button danger icon={<DeleteOutlined />} loading={remove.isPending}>
              Delete
            </Button>
          </Popconfirm>
        )
      }
    >
      {!isNew && opp.isPending ? (
        <Skeleton active />
      ) : !isNew && opp.isError ? (
        <Alert type="error" showIcon message="This opportunity couldn't be loaded." description={opp.error.message} />
      ) : (
        <Space direction="vertical" size="large" style={{ width: "100%" }}>
          {o && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {SOURCE_LABEL[o.source]} · found {o.discovered_on ?? "on an unknown date"}
              {o.source_url && (
                <>
                  {" · "}
                  <a href={o.source_url} target="_blank" rel="noreferrer">
                    <LinkOutlined /> Open the posting
                  </a>
                </>
              )}
            </Typography.Text>
          )}
          {duplicate && (
            <Alert
              type="warning"
              showIcon
              message="You already track this opportunity"
              action={
                <Button size="small" onClick={() => onCreated(duplicate)}>
                  Open it
                </Button>
              }
            />
          )}
          <Form
            form={form}
            layout="vertical"
            onFinish={(v) => save.mutate(v)}
            requiredMark={false}
            // Enter in a one-line field or a date picker must not save half a form: only the button saves.
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.target as HTMLElement).tagName === "INPUT") e.preventDefault();
            }}
            onValuesChange={(changed: Partial<FormValues>) => {
              // An applied date means it was applied to, unless you've already moved it further along.
              if (changed.applied_on && ["saved", "interested", "preparing"].includes(form.getFieldValue("status"))) {
                form.setFieldValue("status", "applied");
              }
            }}
          >
            <Form.Item name="title" label="Title" rules={[{ required: true, whitespace: true, message: "Give it a title" }]}>
              <Input placeholder="Senior Backend Engineer" maxLength={300} />
            </Form.Item>
            <Row gutter={16}>
              <Col span={12}>
                <Form.Item name="company_name" label="Company">
                  <Input maxLength={200} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="kind" label="Type">
                  <Select options={(options.data?.kinds ?? []).map((k) => ({ value: k.key, label: k.label }))} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="status" label="Status">
                  <Select options={(options.data?.statuses ?? []).map((s) => ({ value: s.key, label: s.label }))} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="work_arrangement" label="Work arrangement">
                  <Select options={(options.data?.arrangements ?? []).map((a) => ({ value: a, label: ARRANGEMENT_LABEL[a] ?? a }))} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="country" label="Country">
                  <Input maxLength={100} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="source_url" label="Link to the posting" rules={[{ type: "url", message: "Use a full link, starting with https://" }]}>
                  <Input maxLength={2000} placeholder="https://" />
                </Form.Item>
              </Col>
            </Row>
            <Divider orientation="left" plain>
              Application
            </Divider>
            <Row gutter={16}>
              <Col span={12}>
                <Form.Item name="applied_on" label="Applied on">
                  <DatePicker style={{ width: "100%" }} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="application_method" label="How you applied">
                  <Select allowClear options={(options.data?.methods ?? []).map((m) => ({ value: m.key, label: m.label }))} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="resume_version_id" label="Resume" extra={<Link to="/opportunities?tab=resumes">Manage resumes</Link>}>
                  <Select allowClear placeholder="None recorded" options={(resumes.data ?? []).map((r) => ({ value: r.id, label: r.name }))} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="contact_id" label="Contact (referrer, recruiter or poster)">
                  <RecordSelect kind="contact" current={o?.contact} width="100%" />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="deadline" label="Deadline">
                  <DatePicker style={{ width: "100%" }} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="discovered_on" label="Found on">
                  <DatePicker style={{ width: "100%" }} />
                </Form.Item>
              </Col>
              <Col span={16}>
                <Form.Item name="next_action" label="Next action">
                  <Input maxLength={500} placeholder="Follow up with the recruiter" />
                </Form.Item>
              </Col>
              <Col span={8}>
                <Form.Item name="next_action_on" label="By">
                  <DatePicker style={{ width: "100%" }} />
                </Form.Item>
              </Col>
            </Row>
            <Form.Item name="notes" label="Notes">
              <Input.TextArea autoSize={{ minRows: 3, maxRows: 10 }} maxLength={8000} />
            </Form.Item>
            <Button type="primary" htmlType="submit" loading={save.isPending}>
              {isNew ? "Add opportunity" : "Save changes"}
            </Button>
          </Form>

          {o && <Stages o={o} onChanged={refresh} />}

          {o && (
            <div>
              <Divider orientation="left" plain>
                Outreach about this opportunity
              </Divider>
              {outreach.data && outreach.data.items.length ? (
                <List
                  size="small"
                  dataSource={outreach.data.items}
                  renderItem={(r) => (
                    <List.Item extra={<Tag color={STATUS_COLOR[r.effective_status]}>{r.status_label}</Tag>}>
                      <Link to={`/outreach?open=${r.id}`}>{r.contact.full_name ?? "(no name)"}</Link>
                      <Typography.Text type="secondary"> · {r.purpose_label}</Typography.Text>
                    </List.Item>
                  )}
                />
              ) : (
                <Typography.Text type="secondary">
                  None yet. To ask someone about it, start outreach from their page and choose this opportunity there.
                </Typography.Text>
              )}
            </div>
          )}
        </Space>
      )}
    </Drawer>
  );
}

function Stages({ o, onChanged }: { o: Opportunity; onChanged: () => void }) {
  const today = localDate();
  const { message } = AntApp.useApp();
  const [name, setName] = useState("");
  const [when, setWhen] = useState<Dayjs | null>(null);
  const add = useMutation({
    mutationFn: () => api.addStage(today, o.id, { name: name.trim(), scheduled_at: when ? when.toISOString() : null }),
    onSuccess: () => {
      setName("");
      setWhen(null);
      onChanged();
    },
    onError: (e) => message.error(e.message),
  });
  const update = useMutation({
    mutationFn: ({ stageId, outcome }: { stageId: string; outcome: string }) =>
      api.updateStage(today, o.id, stageId, { outcome: outcome as Opportunity["stages"][number]["outcome"] }),
    onSuccess: onChanged,
    onError: (e) => message.error(e.message),
  });
  const remove = useMutation({
    mutationFn: (stageId: string) => api.deleteStage(o.id, stageId),
    onSuccess: onChanged,
    onError: (e) => message.error(e.message),
  });
  return (
    <div>
      <Divider orientation="left" plain>
        Interview stages
      </Divider>
      {o.stages.length ? (
        <List
          size="small"
          dataSource={o.stages}
          renderItem={(s) => (
            <List.Item
              actions={[
                <Select
                  key="outcome"
                  size="small"
                  value={s.outcome}
                  style={{ width: 150 }}
                  onChange={(outcome) => update.mutate({ stageId: s.id, outcome })}
                  options={Object.entries(OUTCOME_LABEL).map(([value, label]) => ({ value, label }))}
                />,
                <Popconfirm key="delete" title="Remove this stage?" onConfirm={() => remove.mutate(s.id)}>
                  <Button size="small" type="text" icon={<DeleteOutlined />} aria-label="Remove stage" />
                </Popconfirm>,
              ]}
            >
              <Space direction="vertical" size={0}>
                <Typography.Text>{s.name}</Typography.Text>
                {s.scheduled_at && (
                  <Typography.Text type="secondary" style={{ fontSize: 12, fontVariantNumeric: "tabular-nums" }}>
                    {dayjs(s.scheduled_at).format("YYYY-MM-DD HH:mm")}
                  </Typography.Text>
                )}
              </Space>
            </List.Item>
          )}
        />
      ) : (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No interviews recorded" />
      )}
      <Space.Compact style={{ width: "100%", marginTop: 12 }}>
        <Input placeholder="Recruiter screen" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} onPressEnter={() => name.trim() && add.mutate()} />
        <DatePicker showTime={{ format: "HH:mm" }} format="YYYY-MM-DD HH:mm" value={when} onChange={setWhen} placeholder="When" />
        <Button icon={<PlusOutlined />} disabled={!name.trim()} loading={add.isPending} onClick={() => add.mutate()}>
          Add stage
        </Button>
      </Space.Compact>
    </div>
  );
}
