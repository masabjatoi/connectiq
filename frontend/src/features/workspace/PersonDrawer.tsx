import { DeleteOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App as AntApp,
  AutoComplete,
  Button,
  Col,
  DatePicker,
  Divider,
  Drawer,
  Empty,
  Form,
  Input,
  InputNumber,
  List,
  Popconfirm,
  Row,
  Select,
  Space,
  Spin,
  Tag,
  Typography,
} from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useEffect, useState } from "react";

import { ApiError, api } from "../../api/client";
import type { Connection, ContactEventInput, PeopleOptions, Person, PersonInput } from "../../api/types";
import { STATUS_COLORS } from "./people";

interface Props {
  jobId: string;
  connection: Connection | null;
  options: PeopleOptions | undefined;
  onClose: () => void;
  onChanged: () => void;
}

interface FormValues {
  status: PersonInput["status"];
  country?: string;
  location?: string;
  score?: number | null;
  tags: string[];
  notes?: string;
  next_follow_up?: Dayjs | null;
  last_contacted_on?: Dayjs | null;
}

const day = (value: string | null | undefined): Dayjs | null => (value ? dayjs(value) : null);
const iso = (value: Dayjs | null | undefined): string | null => (value ? value.format("YYYY-MM-DD") : null);

function toForm(person: Person): FormValues {
  return {
    status: person.status,
    country: person.country ?? undefined,
    location: person.location ?? undefined,
    score: person.score,
    tags: person.tags,
    notes: person.notes ?? undefined,
    next_follow_up: day(person.next_follow_up),
    last_contacted_on: day(person.last_contacted_on),
  };
}

function toInput(values: FormValues): PersonInput {
  return {
    status: values.status,
    country: values.country?.trim() || null,
    location: values.location?.trim() || null,
    score: values.score ?? null,
    tags: values.tags ?? [],
    notes: values.notes?.trim() || null,
    next_follow_up: iso(values.next_follow_up),
    last_contacted_on: iso(values.last_contacted_on),
  };
}

const errorText = (error: unknown) => (error instanceof ApiError ? error.message : error ? "Something went wrong." : null);

/**
 * Notes, status, country, follow-up and contact history for one person. Saved per person (profile URL), so it shows
 * in every upload that contains them, including newer LinkedIn exports.
 */
export function PersonDrawer({ jobId, connection, options, onClose, onChanged }: Props) {
  const queryClient = useQueryClient();
  const { message } = AntApp.useApp();
  const [form] = Form.useForm<FormValues>();
  const open = connection !== null;
  const person = useQuery({
    queryKey: ["person", jobId, connection?.id],
    queryFn: () => api.person(jobId, connection!.id),
    enabled: open && Boolean(connection?.profile_url),
  });

  useEffect(() => {
    if (person.data) form.setFieldsValue(toForm(person.data));
  }, [person.data, form]);

  const update = (data: Person) => {
    queryClient.setQueryData(["person", jobId, connection?.id], data);
    onChanged();
  };
  const save = useMutation({
    mutationFn: (values: FormValues) => api.savePerson(jobId, connection!.id, toInput(values)),
    onSuccess: (data) => {
      update(data);
      message.success("Saved. It shows for this person in all your uploads, including newer exports.");
    },
  });
  const forget = useMutation({
    mutationFn: () => api.forgetPerson(jobId, connection!.id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["person", jobId, connection?.id] });
      onChanged();
      message.success("Everything saved about this person was deleted.");
    },
  });

  const name = connection?.full_name ?? "this person";
  const subtitle = [connection?.position, connection?.company].filter(Boolean).join(" at ");
  return (
    <Drawer open={open} width={640} title={`Details: ${name}`} onClose={onClose} destroyOnClose>
      {subtitle && <Typography.Paragraph type="secondary">{subtitle}</Typography.Paragraph>}
      {connection && !connection.profile_url && (
        <Alert type="info" showIcon message="This row has no LinkedIn profile URL, so details can't be saved for it." />
      )}
      {person.isFetching && !person.data && <Spin />}
      {person.isError && <Alert type="error" showIcon message={errorText(person.error)} />}
      {person.data && (
        <>
          <Form<FormValues> form={form} layout="vertical" onFinish={(values) => save.mutate(values)} initialValues={toForm(person.data)}>
            <Row gutter={12}>
              <Col span={12}>
                <Form.Item name="status" label="Status">
                  <Select
                    options={(options?.statuses ?? []).map((s) => ({
                      value: s.key,
                      label: <Tag color={STATUS_COLORS[s.key as PersonInput["status"]]}>{s.label}</Tag>,
                    }))}
                    aria-label="Status"
                  />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="score" label="Score (0 to 100)">
                  <InputNumber min={0} max={100} style={{ width: "100%" }} aria-label="Score" />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="country" label="Country">
                  <AutoComplete
                    allowClear
                    placeholder="Type or pick a country"
                    options={(options?.countries ?? []).map((c) => ({ value: c.value }))}
                    filterOption={(input, option) => String(option?.value ?? "").toLowerCase().includes(input.toLowerCase())}
                    maxLength={80}
                    aria-label="Country"
                  />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="location" label="City or region">
                  <Input maxLength={120} aria-label="City or region" />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="next_follow_up" label="Next follow-up">
                  <DatePicker style={{ width: "100%" }} aria-label="Next follow-up" />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="last_contacted_on" label="Last contacted">
                  <DatePicker style={{ width: "100%" }} aria-label="Last contacted" />
                </Form.Item>
              </Col>
              <Col span={24}>
                <Form.Item name="tags" label="Tags" extra="Up to 10, for example Top 20 or Hiring.">
                  <Select
                    mode="tags"
                    maxCount={10}
                    tokenSeparators={[",", ";"]}
                    options={(options?.tags ?? []).map((t) => ({ value: t.value, label: t.value }))}
                    aria-label="Tags"
                  />
                </Form.Item>
              </Col>
              <Col span={24}>
                <Form.Item name="notes" label="Notes">
                  <Input.TextArea rows={5} maxLength={5000} showCount aria-label="Notes" />
                </Form.Item>
              </Col>
            </Row>
            {save.isError && <Alert type="error" showIcon style={{ marginBottom: 12 }} message={errorText(save.error)} />}
            <Space>
              <Button type="primary" htmlType="submit" loading={save.isPending}>
                Save
              </Button>
              {person.data.saved && (
                <Popconfirm
                  title="Delete everything saved about this person?"
                  description="Notes, status, tags, follow-up and the contact history. This can't be undone."
                  okText="Delete"
                  okButtonProps={{ danger: true }}
                  onConfirm={() => forget.mutate()}
                >
                  <Button danger loading={forget.isPending}>
                    Delete saved details
                  </Button>
                </Popconfirm>
              )}
            </Space>
          </Form>

          <Divider />
          <ContactHistory jobId={jobId} connectionId={connection!.id} person={person.data} options={options} onUpdated={update} />
        </>
      )}
    </Drawer>
  );
}

function ContactHistory({
  jobId,
  connectionId,
  person,
  options,
  onUpdated,
}: {
  jobId: string;
  connectionId: string;
  person: Person;
  options: PeopleOptions | undefined;
  onUpdated: (person: Person) => void;
}) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState<ContactEventInput>({
    occurred_on: dayjs().format("YYYY-MM-DD"),
    channel: "linkedin",
    direction: "outbound",
    summary: null,
  });
  const add = useMutation({
    mutationFn: () => api.addContact(jobId, connectionId, draft),
    onSuccess: (data) => {
      onUpdated(data);
      setDraft({ ...draft, summary: null });
    },
  });
  const remove = useMutation({
    mutationFn: (eventId: string) => api.deleteContact(eventId),
    onSuccess: async () => {
      const fresh = await queryClient.fetchQuery({ queryKey: ["person", jobId, connectionId], queryFn: () => api.person(jobId, connectionId) });
      onUpdated(fresh);
    },
  });
  const channelLabel = Object.fromEntries((options?.channels ?? []).map((c) => [c.key, c.label]));

  return (
    <>
      <Typography.Title level={5}>Contact history</Typography.Title>
      <Typography.Paragraph type="secondary">
        Logging a contact updates "Last contacted" and moves Not contacted or To contact forward (a reply moves it to Replied).
      </Typography.Paragraph>
      <Space.Compact block style={{ marginBottom: 8 }}>
        <DatePicker
          value={dayjs(draft.occurred_on)}
          allowClear={false}
          onChange={(d) => d && setDraft({ ...draft, occurred_on: d.format("YYYY-MM-DD") })}
          aria-label="Contact date"
        />
        <Select
          value={draft.channel}
          style={{ width: 120 }}
          options={(options?.channels ?? []).map((c) => ({ value: c.key, label: c.label }))}
          onChange={(channel) => setDraft({ ...draft, channel })}
          aria-label="Channel"
        />
        <Select
          value={draft.direction}
          style={{ width: 130 }}
          options={[
            { value: "outbound", label: "I contacted" },
            { value: "inbound", label: "They replied" },
          ]}
          onChange={(direction) => setDraft({ ...draft, direction })}
          aria-label="Direction"
        />
      </Space.Compact>
      <Space.Compact block>
        <Input
          placeholder="What happened (optional)"
          maxLength={1000}
          value={draft.summary ?? ""}
          onChange={(e) => setDraft({ ...draft, summary: e.target.value || null })}
          onPressEnter={() => add.mutate()}
          aria-label="Contact summary"
        />
        <Button type="primary" onClick={() => add.mutate()} loading={add.isPending}>
          Log contact
        </Button>
      </Space.Compact>
      {(add.isError || remove.isError) && (
        <Alert type="error" showIcon style={{ marginTop: 8 }} message={errorText(add.error ?? remove.error)} />
      )}
      {person.events.length === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No contacts logged yet" />
      ) : (
        <List
          style={{ marginTop: 12 }}
          size="small"
          dataSource={person.events}
          renderItem={(e) => (
            <List.Item
              actions={[
                <Popconfirm key="delete" title="Delete this contact?" okText="Delete" onConfirm={() => remove.mutate(e.id)}>
                  <Button size="small" type="text" icon={<DeleteOutlined />} aria-label="Delete contact" loading={remove.isPending && remove.variables === e.id} />
                </Popconfirm>,
              ]}
            >
              <List.Item.Meta
                title={
                  <Space size={6}>
                    <span>{e.occurred_on}</span>
                    <Tag>{channelLabel[e.channel] ?? e.channel}</Tag>
                    <Tag color={e.direction === "inbound" ? "green" : "blue"}>{e.direction === "inbound" ? "They replied" : "I contacted"}</Tag>
                  </Space>
                }
                description={e.summary ?? undefined}
              />
            </List.Item>
          )}
        />
      )}
    </>
  );
}
