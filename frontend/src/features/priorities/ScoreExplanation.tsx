import { Col, Progress, Row, Space, Tag, Typography } from "antd";

import type { Confidence, ContactScore, Dimension, ScoreFactor } from "../../api/types";
import { showDateTime } from "../../lib/dates";

export const DIMENSION_LABEL: Record<Dimension, string> = {
  fit: "Objective fit",
  opportunity: "Opportunity",
  relationship: "Relationship",
  evidence: "Evidence",
};

export const DIMENSION_HELP: Record<Dimension, string> = {
  fit: "How well their role, location and company match this objective.",
  opportunity: "How much they could help: seniority and a current company.",
  relationship: "What you already have with them: messages, replies, how long you've been connected.",
  evidence: "How much of what this score uses is actually known.",
};

export const CONFIDENCE_COLOR: Record<Confidence, string> = { high: "green", medium: "gold", low: "default" };

export function scoreColor(score: number): string {
  return score >= 70 ? "#389e0d" : score >= 45 ? "#d48806" : "#8c8c8c";
}

function FactorList({ title, factors, color }: { title: string; factors: ScoreFactor[]; color: string }) {
  if (!factors.length) return null;
  return (
    <div>
      <Typography.Text strong>{title}</Typography.Text>
      <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>
        {factors.map((f, i) => (
          <li key={`${f.label}-${i}`}>
            <Typography.Text>{f.label}</Typography.Text>{" "}
            {f.points !== 0 && (
              <Typography.Text style={{ color }}>
                {f.points > 0 ? `+${f.points}` : f.points}
              </Typography.Text>
            )}{" "}
            <Typography.Text type="secondary">({DIMENSION_LABEL[f.dimension].toLowerCase()})</Typography.Text>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Why a contact got this score: the four dimensions, what raised and lowered it, what's missing, and the next step. */
export function ScoreExplanation({ score }: { score: ContactScore }) {
  const dims = Object.keys(DIMENSION_LABEL) as Dimension[];
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Row gutter={[16, 8]}>
        {dims.map((d) => (
          <Col key={d} xs={12} md={6}>
            <Typography.Text type="secondary" title={DIMENSION_HELP[d]}>
              {DIMENSION_LABEL[d]}
            </Typography.Text>
            <Progress percent={score.dimensions[d]} size="small" strokeColor={scoreColor(score.dimensions[d])} format={(p) => p} />
          </Col>
        ))}
      </Row>
      <Row gutter={[24, 12]}>
        <Col xs={24} md={12}>
          <FactorList title="Raised the score" factors={score.positives.filter((f) => f.dimension !== "evidence")} color="#389e0d" />
        </Col>
        <Col xs={24} md={12}>
          <FactorList title="Held it back" factors={score.negatives} color="#cf1322" />
        </Col>
      </Row>
      <Space wrap size={[4, 4]}>
        <Typography.Text strong>Missing:</Typography.Text>
        {score.missing.length ? score.missing.map((m) => <Tag key={m}>{m}</Tag>) : <Typography.Text type="secondary">nothing this score uses</Typography.Text>}
      </Space>
      <Space wrap size={[4, 4]}>
        <Typography.Text strong>Evidence used:</Typography.Text>
        {score.positives
          .filter((f) => f.dimension === "evidence")
          .map((f) => (
            <Tag key={f.label}>{f.label}</Tag>
          ))}
      </Space>
      <Typography.Text>
        <Typography.Text strong>Suggested next step:</Typography.Text> {score.recommended_action}
      </Typography.Text>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        Model version {score.model_version} · scored {showDateTime(score.computed_at)} · confidence {score.confidence}. A score
        ranks people for this objective; it is not the chance of a reply, a job or a referral.
      </Typography.Text>
    </Space>
  );
}
