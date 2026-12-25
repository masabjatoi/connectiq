import { useQuery } from "@tanstack/react-query";
import { Card, Collapse, Empty, Skeleton, Space, Tag, Typography } from "antd";
import { Link } from "react-router-dom";

import { api } from "../../api/client";
import { CONFIDENCE_COLOR, ScoreExplanation, scoreColor } from "./ScoreExplanation";
import { SectionTitle } from "../../components/PageHeader";
import { showDate } from "../../lib/dates";

/** This person's current score for each objective you've ranked, explained, plus earlier scores. */
export function ScoresCard({ contactId }: { contactId: string }) {
  const scores = useQuery({ queryKey: ["contact-scores", contactId], queryFn: () => api.contactScores(contactId) });
  const objectives = useQuery({ queryKey: ["priority-objectives"], queryFn: api.priorityObjectives, staleTime: 60_000 });
  const label = (key: string) => objectives.data?.find((o) => o.key === key)?.label ?? key;
  return (
    <Card className="section" title={<SectionTitle title={"Priority scores"} description="How this person ranks for each of your goals, and why." />} extra={<Link to="/priorities">Priorities</Link>}>
      {scores.isPending ? (
        <Skeleton active />
      ) : !scores.data?.current.length ? (
        <Empty description="Not scored yet. Scores appear here once this person is ranked for one of your daily objectives." />
      ) : (
        <Space direction="vertical" style={{ width: "100%" }}>
          <Collapse
            items={scores.data.current.map((s) => ({
              key: s.objective_key,
              label: (
                <Space wrap>
                  <Typography.Text strong style={{ color: scoreColor(s.score) }}>
                    {s.score}
                  </Typography.Text>
                  <Typography.Text>{label(s.objective_key)}</Typography.Text>
                  <Tag color={CONFIDENCE_COLOR[s.confidence]}>{s.confidence} confidence</Tag>
                </Space>
              ),
              children: <ScoreExplanation score={s} />,
            }))}
          />
          {scores.data.history.length > 0 && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              Earlier scores:{" "}
              {scores.data.history
                .map((h) => `${label(h.objective_key)} ${h.score} (v${h.model_version}, ${showDate(h.computed_at)})`)
                .join(" · ")}
            </Typography.Text>
          )}
        </Space>
      )}
    </Card>
  );
}
