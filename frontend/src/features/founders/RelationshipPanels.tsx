import { Button, Card, Col, DatePicker, Form, Input, Modal, Row, Select, Timeline } from "antd";
import dayjs from "dayjs";
import type { Dayjs } from "dayjs";
import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../../api/client";
import { SectionTitle } from "../../components/PageHeader";
import { showDate, showDateTime } from "../../lib/dates";
import { choices, day, labelOf, useFounderChange } from "./shared";
import type { PanelProps } from "./shared";
import type { FounderUpdate } from "./types";

export function NextStepPanel({ f, o }: PanelProps) {
  const change = useFounderChange((v: FounderUpdate) => api.updateFounder(f.id, v), "Saved.");
  return (
    <Card className="section" title={<SectionTitle title="Where it stands" description="The stage and your next step. You decide both." />}>
      <Form<{ next_action?: string; next_action_on?: Dayjs | null; notes?: string }>
        key={f.id}
        layout="vertical"
        initialValues={{ next_action: f.next_action, next_action_on: f.next_action_on ? dayjs(f.next_action_on) : null, notes: f.notes }}
        onFinish={(v) => change.mutate({ next_action: v.next_action?.trim() || null, next_action_on: day(v.next_action_on), notes: v.notes?.trim() || null })}
      >
        <Form.Item label="Stage">
          <Select value={f.stage} aria-label="Stage" options={choices(o?.pipeline)} onChange={(stage: string) => change.mutate({ stage })} />
        </Form.Item>
        <Form.Item name="next_action" label="Next step">
          <Input maxLength={500} />
        </Form.Item>
        <Form.Item name="next_action_on" label="On">
          <DatePicker format="D MMM YYYY" style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item name="notes" label="Your notes">
          <Input.TextArea rows={3} maxLength={10000} />
        </Form.Item>
        <Button htmlType="submit" loading={change.isPending}>
          Save
        </Button>
      </Form>
    </Card>
  );
}

export function ScorePanel({ f, o }: PanelProps) {
  return (
    <Card
      className="section"
      title={
        <SectionTitle
          title={f.tier ? `Score ${f.score} of 100` : "No score yet"}
          description={f.tier ? labelOf(o?.tiers, String(f.tier)) : "Research them first: a low number now would only mean nobody has looked."}
        />
      }
    >
      <p className="founder-quiet">
        Opportunity {f.opportunity_score} of 100. Relationship {f.relationship_score} of 100.
      </p>
      <ul className="plain-list founder-score">
        {f.score_detail.map((d) => (
          <li key={d.key}>
            <div className="founder-score-head">
              <span>{d.label}</span>
              <span>
                {d.points}/{d.max}
              </span>
            </div>
            <div className="founder-meter" aria-hidden="true">
              <span style={{ width: `${(d.points / d.max) * 100}%` }} />
            </div>
            <span className="founder-quiet">{d.why}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function StepModal({ id, open, onClose }: { id: string; open: boolean; onClose: () => void }) {
  const [form] = Form.useForm<{ what: string; details?: string; on: Dayjs }>();
  const log = useFounderChange((v: { what: string; details: string | null; on: string }) => api.logEngagement(id, v), "Logged.", onClose);
  return (
    <Modal open={open} title="Log a step" okText="Save" onCancel={onClose} onOk={() => form.submit()} confirmLoading={log.isPending} destroyOnHidden>
      <Form
        form={form}
        layout="vertical"
        preserve={false}
        initialValues={{ on: dayjs() }}
        onFinish={(v) => log.mutate({ what: v.what.trim(), details: v.details?.trim() || null, on: v.on.format("YYYY-MM-DD") })}
      >
        <Form.Item name="what" label="What you did" rules={[{ required: true, min: 3, whitespace: true, message: "Say what you did." }]}>
          <Input maxLength={300} placeholder="Commented on their launch post" />
        </Form.Item>
        <Form.Item name="on" label="When" rules={[{ required: true, message: "Pick a day." }]}>
          <DatePicker format="D MMM YYYY" maxDate={dayjs()} allowClear={false} />
        </Form.Item>
        <Form.Item name="details" label="Details (optional)">
          <Input.TextArea rows={2} maxLength={2000} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

export function RelationshipPanel({ f }: PanelProps) {
  const [adding, setAdding] = useState(false);
  return (
    <Row gutter={[16, 16]}>
      <Col xs={24} xl={12}>
        <Card
          className="section"
          title={<SectionTitle title="What you've done" description="Comments, introductions and other steps outside messages." />}
          extra={<Button onClick={() => setAdding(true)}>Log a step</Button>}
        >
          {f.engagements.length ? (
            <ul className="plain-list founder-log">
              {f.engagements.map((e) => (
                <li key={e.id}>
                  <span className="founder-quiet">{showDate(e.on)}</span>
                  <span>
                    {e.what}
                    {e.details && <span className="founder-quiet"> {e.details}</span>}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="founder-quiet">Nothing logged yet.</p>
          )}
          <h3>Messages</h3>
          <p className="founder-quiet">{f.reach_note}</p>
          {f.contact_id && <Link to={`/connections/${f.contact_id}?tab=conversations`}>Open conversations</Link>}
        </Card>
      </Col>
      <Col xs={24} xl={12}>
        <Card className="section" title={<SectionTitle title="History" description="Every change to this record." />}>
          {f.history.length ? (
            <Timeline
              items={f.history.map((h) => ({
                children: (
                  <>
                    <div>{h.what}</div>
                    <span className="founder-quiet">
                      {showDateTime(h.at)} · {h.who}
                    </span>
                  </>
                ),
              }))}
            />
          ) : (
            <p className="founder-quiet">No changes yet.</p>
          )}
        </Card>
      </Col>
      <StepModal id={f.id} open={adding} onClose={() => setAdding(false)} />
    </Row>
  );
}
