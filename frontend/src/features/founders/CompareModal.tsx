import { useQuery } from "@tanstack/react-query";
import { Alert, Modal, Skeleton, Table } from "antd";
import { Link } from "react-router-dom";

import { api } from "../../api/client";
import { REACH, labelOf, placeOf, useFounderOptions } from "./shared";
import type { FounderDetail } from "./types";

export function CompareModal({ ids, onClose }: { ids: string[]; onClose: () => void }) {
  const options = useFounderOptions();
  const o = options.data;
  const found = useQuery({ queryKey: ["founders", "compare", ids], queryFn: () => api.compareFounders(ids), enabled: ids.length > 1 });
  const rows: [string, (f: FounderDetail) => React.ReactNode][] = [
    ["Company", (f) => f.company_name],
    ["What it does", (f) => f.summary ?? "Not researched"],
    ["Company type", (f) => labelOf(o?.venture_types, f.venture_type) || "Not known"],
    ["Based in", (f) => (placeOf(f) ? `${placeOf(f)}${f.connected ? "" : " (company)"}` : "Not known")],
    ["Founder", (f) => labelOf(o?.statuses, f.status)],
    ["Contact", (f) => REACH[f.reach]],
    ["Best idea", (f) => f.best_idea ?? "None yet"],
    ["Total score", (f) => <strong>{f.score}</strong>],
    ...(found.data?.[0]?.score_detail ?? []).map(
      (d): [string, (f: FounderDetail) => React.ReactNode] => [`${d.label} (of ${d.max})`, (f) => f.score_detail.find((x) => x.key === d.key)?.points ?? 0],
    ),
    ["Still unknown", (f) => f.missing_topics.join(", ") || "Nothing important"],
  ];
  return (
    <Modal open={ids.length > 1} title="Compare founders" footer={null} width={960} onCancel={onClose}>
      {found.isError ? (
        <Alert type="error" showIcon message={found.error.message} />
      ) : found.data ? (
        <Table
          size="small"
          pagination={false}
          rowKey="label"
          scroll={{ x: 640 }}
          dataSource={rows.map(([label, value]) => ({ label, value }))}
          columns={[
            { title: "", dataIndex: "label", width: 200, fixed: "left" },
            ...found.data.map((f) => ({
              title: <Link to={`/founders/${f.id}`}>{f.name}</Link>,
              key: f.id,
              render: (_: unknown, r: { value: (f: FounderDetail) => React.ReactNode }) => r.value(f),
            })),
          ]}
        />
      ) : (
        <Skeleton active />
      )}
    </Modal>
  );
}
