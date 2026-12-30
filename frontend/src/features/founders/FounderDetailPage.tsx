import { ArrowLeftOutlined, EnvironmentOutlined, LinkOutlined } from "@ant-design/icons";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Card, Col, Popconfirm, Row, Skeleton, Space, Tabs } from "antd";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { ApiError, api } from "../../api/client";
import { showDate } from "../../lib/dates";
import { ApproachPanel } from "./ApproachPanel";
import { EditDetailsModal } from "./EditDetailsModal";
import { IdeasPanel } from "./IdeasPanel";
import { NextStepPanel, RelationshipPanel, ScorePanel } from "./RelationshipPanels";
import { ResearchPanel } from "./ResearchPanel";
import { ReachTag, StatusTag, TierTag, companyLine, errorText, labelOf, placeKind, placeOf, useFounder, useFounderOptions } from "./shared";

export function FounderDetailPage() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const [editing, setEditing] = useState(false);
  const founder = useFounder(id);
  const options = useFounderOptions();
  const navigate = useNavigate();
  const client = useQueryClient();
  const { message } = AntApp.useApp();
  const remove = useMutation({
    mutationFn: () => api.deleteFounder(id),
    onSuccess: () => {
      navigate("/founders?tab=directory");
      client.removeQueries({ queryKey: ["founders", "one", id] });
      void client.invalidateQueries({ queryKey: ["founders"] });
    },
    onError: (e) => message.error(errorText(e, "That couldn't be removed.")),
  });
  if (founder.isPending) return <Skeleton active />;
  if (founder.isError) {
    const gone = founder.error instanceof ApiError && [404, 422].includes(founder.error.status);
    return (
      <Alert
        type={gone ? "warning" : "error"}
        showIcon
        message={gone ? "This founder doesn't exist." : "The founder couldn't be loaded."}
        action={<Link to="/founders">Back to Founders</Link>}
      />
    );
  }
  const f = founder.data;
  const o = options.data;
  const company = companyLine(f, o);
  return (
    <div className="page-stack">
      <Card className="person-header">
        <div className="person-header-row">
          <div className="person-header-text">
            <Link to="/founders?tab=directory" className="page-back">
              <ArrowLeftOutlined /> Founders
            </Link>
            <h1 className="page-title">{f.name}</h1>
            <div className="person-role">
              {f.headline ?? labelOf(o?.roles, f.role)}
              {f.company_name && <> · {f.company_id ? <Link to={`/companies/${f.company_id}`}>{f.company_name}</Link> : f.company_name}</>}
            </div>
            {f.summary && <p className="founder-summary">{f.summary}</p>}
            <div className="person-meta">
              <span>
                <EnvironmentOutlined /> {placeOf(f) ? `${placeKind(f)} ${placeOf(f)}` : "Location unknown"}
              </span>
              {company && <span>{company}</span>}
              {f.connected_on && <span>Connected {showDate(f.connected_on)}</span>}
            </div>
            <Space wrap size={[8, 8]} className="person-tags">
              <StatusTag founder={f} />
              <ReachTag founder={f} />
              <TierTag founder={f} options={o?.tiers} />
              {f.website && (
                <a href={f.website} target="_blank" rel="noreferrer noopener">
                  <LinkOutlined /> Website
                </a>
              )}
              {f.profile_url && (
                <a href={f.profile_url} target="_blank" rel="noreferrer noopener">
                  <LinkOutlined /> LinkedIn profile
                </a>
              )}
              {f.contact_id && <Link to={`/connections/${f.contact_id}`}>Contact page</Link>}
            </Space>
          </div>
          <div className="page-actions">
            <Button onClick={() => setEditing(true)}>Edit details</Button>
            {!f.connected && (
              <Popconfirm title="Remove this founder and all their research?" okText="Remove" onConfirm={() => remove.mutate()}>
                <Button danger loading={remove.isPending}>
                  Remove
                </Button>
              </Popconfirm>
            )}
          </div>
        </div>
      </Card>
      {f.off_limits_reason && <Alert type="warning" showIcon message="Left out of plans and drafts" description={f.off_limits_reason} />}
      <Tabs
        className="page-tabs"
        activeKey={params.get("tab") ?? "work"}
        onChange={(key) => setParams(key === "work" ? {} : { tab: key }, { replace: true })}
        items={[
          {
            key: "work",
            label: "Research and approach",
            children: (
              <Row gutter={[16, 16]}>
                <Col xs={24} xl={16}>
                  <div className="page-stack">
                    <ApproachPanel f={f} o={o} />
                    <IdeasPanel f={f} o={o} />
                    <ResearchPanel f={f} o={o} />
                  </div>
                </Col>
                <Col xs={24} xl={8}>
                  <div className="page-stack">
                    <NextStepPanel f={f} o={o} />
                    <ScorePanel f={f} o={o} />
                  </div>
                </Col>
              </Row>
            ),
          },
          { key: "relationship", label: "Relationship and history", children: <RelationshipPanel f={f} o={o} /> },
        ]}
      />
      <EditDetailsModal f={f} o={o} open={editing} onClose={() => setEditing(false)} />
    </div>
  );
}
