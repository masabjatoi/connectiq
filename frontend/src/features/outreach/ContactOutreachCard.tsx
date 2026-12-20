import { useQuery } from "@tanstack/react-query";
import { Card, Empty, List, Skeleton, Space, Tag, Typography } from "antd";
import { Link } from "react-router-dom";

import { api } from "../../api/client";
import { localDate } from "../../lib/dates";
import { STATUS_COLOR } from "./OutreachDrawer";
import { StartOutreachButton } from "./StartOutreachButton";
import { SectionTitle } from "../../components/PageHeader";

/** Outreach with this person, on their contact page. */
export function ContactOutreachCard({ contactId, name }: { contactId: string; name: string | null }) {
  const today = localDate();
  const q = useQuery({
    queryKey: ["contact-outreach", contactId, today],
    queryFn: () => api.outreachList(today, { contact_id: contactId, page: 1, page_size: 50 }),
  });
  return (
    <Card className="section" title={<SectionTitle title={"Outreach"} description="Conversations you started with this person through ConnectIQ." />} extra={<StartOutreachButton contactId={contactId} name={name} size="small" />}>
      {q.isPending ? (
        <Skeleton active paragraph={{ rows: 1 }} />
      ) : !q.data?.items.length ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No outreach with this person yet." />
      ) : (
        <List
          size="small"
          dataSource={q.data.items}
          renderItem={(o) => (
            <List.Item>
              <Space direction="vertical" size={0} style={{ width: "100%" }}>
                <Space wrap>
                  <Link to={`/outreach?open=${o.id}`}>{o.purpose_label}</Link>
                  <Tag color={STATUS_COLOR[o.effective_status]}>{o.status_label}</Tag>
                  {o.next_follow_up_on && <Typography.Text type="secondary">Follow up {o.next_follow_up_on}</Typography.Text>}
                </Space>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  {o.next_step}
                </Typography.Text>
              </Space>
            </List.Item>
          )}
        />
      )}
    </Card>
  );
}
