import { useQuery } from "@tanstack/react-query";
import { Card, Empty, List, Skeleton, Space, Tag, Typography } from "antd";
import dayjs from "dayjs";
import { Link } from "react-router-dom";

import { api } from "../../api/client";
import { localDate } from "../../lib/dates";
import { OPPORTUNITY_COLOR, labelOf } from "./labels";
import { SectionTitle } from "../../components/PageHeader";

/** Opportunities this person is linked to, and research and posts saved about them, on their contact page. */
export function ContactCareerCard({ contactId }: { contactId: string }) {
  const today = localDate();
  const options = useQuery({ queryKey: ["career-options"], queryFn: api.careerOptions, staleTime: Infinity });
  const opps = useQuery({
    queryKey: ["opportunities", "contact", contactId, today],
    queryFn: () => api.opportunities(today, { contact_id: contactId, page: 1, page_size: 20 }),
  });
  const items = useQuery({
    queryKey: ["saved-items", "contact", contactId],
    queryFn: () => api.savedItems({ contact_id: contactId, page: 1, page_size: 20 }),
  });
  const loading = opps.isPending || items.isPending;
  const none = !loading && !opps.data?.items.length && !items.data?.items.length;
  return (
    <Card className="section" title={<SectionTitle title={"Opportunities and research"} description="Jobs and leads linked to this person, and what you saved or researched about them." />}>
      {loading ? (
        <Skeleton active paragraph={{ rows: 1 }} />
      ) : none ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description="Nothing linked to this person yet. To link them, open an opportunity or a saved post and choose them as the contact."
        />
      ) : (
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          {!!opps.data?.items.length && (
            <List
              size="small"
              header={<Typography.Text type="secondary">Opportunities</Typography.Text>}
              dataSource={opps.data.items}
              renderItem={(o) => (
                <List.Item extra={<Tag color={OPPORTUNITY_COLOR[o.status]}>{labelOf(options.data?.statuses, o.status)}</Tag>}>
                  <Space direction="vertical" size={0}>
                    <Link to={`/opportunities?open=${o.id}`}>{o.title}</Link>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      {[o.company?.name ?? o.company_name, o.next_action].filter(Boolean).join(" · ")}
                    </Typography.Text>
                  </Space>
                </List.Item>
              )}
            />
          )}
          {!!items.data?.items.length && (
            <List
              size="small"
              header={<Typography.Text type="secondary">Research and saved posts</Typography.Text>}
              dataSource={items.data.items}
              renderItem={(it) => (
                <List.Item>
                  <Space direction="vertical" size={0} style={{ width: "100%" }}>
                    <Link to={`/saved-posts`}>{it.title ?? labelOf(options.data?.item_kinds, it.kind)}</Link>
                    {(it.notes || it.summary) && (
                      <Typography.Paragraph type="secondary" ellipsis={{ rows: 2 }} style={{ margin: 0, fontSize: 12 }}>
                        {it.notes ?? it.summary}
                      </Typography.Paragraph>
                    )}
                    {it.saved_at && (
                      <Typography.Text type="secondary" style={{ fontSize: 12, fontVariantNumeric: "tabular-nums" }}>
                        {dayjs(it.saved_at).format("YYYY-MM-DD")}
                      </Typography.Text>
                    )}
                  </Space>
                </List.Item>
              )}
            />
          )}
        </Space>
      )}
    </Card>
  );
}
