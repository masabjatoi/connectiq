import { LinkOutlined, PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App as AntApp, Button, Checkbox, Empty, Input, Segmented, Select, Space, Table } from "antd";
import type { TableColumnsType } from "antd";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { api } from "../../api/client";
import { count } from "../../lib/plural";
import { AddFounderModal } from "./AddFounderModal";
import { CompareModal } from "./CompareModal";
import { activeFilters, directoryQuery, withFilter } from "./filters";
import type { FilterKey } from "./filters";
import { ReachTag, StatusTag, TierTag, choices, companyLine, errorText, labelOf, placeOf, useFounderOptions } from "./shared";
import type { Founder } from "./types";

const PAGE_SIZE = 25;
const MORE: FilterKey[] = ["city", "industry", "company_stage", "connected", "role", "idea_kind", "tier", "research_status", "stage", "include_off_limits"];

export function FounderDirectory() {
  const [params, setParams] = useSearchParams();
  const [adding, setAdding] = useState(false);
  const [comparing, setComparing] = useState(false);
  const [showMore, setShowMore] = useState(false);
  const [chosen, setChosen] = useState<string[]>([]);
  const client = useQueryClient();
  const { message } = AntApp.useApp();
  const options = useFounderOptions();
  const o = options.data;
  const page = Number(params.get("page")) || 1;
  const sort = params.get("sort") ?? undefined;
  const order = params.get("order") ?? undefined;
  const query = { ...directoryQuery(params), page, page_size: PAGE_SIZE, sort, order };
  const list = useQuery({ queryKey: ["founders", "list", query], queryFn: () => api.founders(query), placeholderData: (prev) => prev });
  const set = (key: FilterKey, value: string | undefined) => setParams(withFilter(params, key, value), { replace: true });
  const research = useMutation({
    mutationFn: () => api.startFounderResearch({ founder_ids: chosen }),
    onSuccess: (r) => {
      message.success(`Researching ${count(r.total, "founder")} in the background.`);
      setChosen([]);
      void client.invalidateQueries({ queryKey: ["founders"] });
    },
    onError: (e) => message.error(errorText(e, "Research couldn't start.")),
  });
  const pick = (key: FilterKey, placeholder: string, items: { value: string; label: string }[], width = 160) => (
    <Select
      key={key}
      allowClear
      showSearch
      optionFilterProp="label"
      placeholder={placeholder}
      aria-label={placeholder}
      style={{ width }}
      value={params.get(key) ?? undefined}
      onChange={(v: string | undefined) => set(key, v)}
      options={items}
    />
  );
  // The rest open with "More filters", and by themselves when one of them is set.
  const moreSet = MORE.filter((k) => params.get(k)).length;
  const moreOpen = showMore || moreSet > 0;
  const plain = (values: string[] | undefined) => (values ?? []).map((v) => ({ value: v, label: v }));
  const clear = () => setParams(new URLSearchParams({ tab: "directory" }), { replace: true });

  return (
    <div className="page-stack">
      <div className="founder-toolbar">
        <Segmented
          value={params.get("reached") ?? "false"}
          onChange={(v) => set("reached", v === "false" ? undefined : String(v))}
          options={[
            { value: "false", label: "Not contacted yet" },
            { value: "true", label: "Already contacted" },
            { value: "any", label: "Everyone" },
          ]}
        />
        <Button icon={<PlusOutlined />} onClick={() => setAdding(true)}>
          Add founder
        </Button>
      </div>
      <Space wrap>
        <Input.Search
          key={params.get("q") ?? ""}
          allowClear
          placeholder="Name, company, title or place"
          aria-label="Search founders"
          style={{ width: 260 }}
          defaultValue={params.get("q") ?? ""}
          onSearch={(v) => set("q", v.trim() || undefined)}
        />
        {pick("segment", "Any region", choices(o?.segments), 170)}
        {pick("country", "Any country", plain(o?.countries))}
        {pick("venture_type", "Any company type", choices(o?.venture_types), 180)}
        {pick("founder_status", "Any founder status", choices(o?.statuses), 210)}
        {moreSet === 0 && (
          <Button type="text" onClick={() => setShowMore((v) => !v)} aria-expanded={moreOpen}>
            {moreOpen ? "Fewer filters" : "More filters"}
          </Button>
        )}
        {moreOpen && (
          <>
            {pick("city", "Any city", plain(o?.cities))}
            {pick("industry", "Any industry", plain(o?.industries), 200)}
            {pick("company_stage", "Any company stage", choices(o?.company_stages), 180)}
            {pick(
              "connected",
              "Connected or not",
              [
                { value: "true", label: "Your connections" },
                { value: "false", label: "Outside your network" },
              ],
              180,
            )}
            {pick("role", "Any role", choices(o?.roles))}
            {pick("idea_kind", "Any opportunity", choices(o?.idea_kinds), 200)}
            {pick("tier", "Any priority", choices(o?.tiers), 180)}
            {pick("research_status", "Any research", choices(o?.research_statuses), 180)}
            {pick("stage", "Any stage", choices(o?.pipeline), 200)}
            <Checkbox checked={params.get("include_off_limits") === "true"} onChange={(e) => set("include_off_limits", e.target.checked ? "true" : undefined)}>
              Show people left out
            </Checkbox>
          </>
        )}
        {activeFilters(params) > 0 && (
          <Button type="link" onClick={clear}>
            Clear filters
          </Button>
        )}
      </Space>
      {chosen.length > 0 && (
        <div className="founder-selection" role="status">
          <span>{count(chosen.length, "founder")} selected</span>
          <Button size="small" type="primary" loading={research.isPending} onClick={() => research.mutate()}>
            Research selected
          </Button>
          <Button size="small" disabled={chosen.length < 2 || chosen.length > 4} onClick={() => setComparing(true)}>
            Compare (2 to 4)
          </Button>
          <Button size="small" type="text" onClick={() => setChosen([])}>
            Clear
          </Button>
        </div>
      )}
      {list.isError ? (
        <Alert type="error" showIcon message="Founders couldn't be loaded." description={list.error.message} />
      ) : (
        <Table<Founder>
          rowKey="id"
          size="middle"
          loading={list.isFetching && !list.data}
          dataSource={list.data?.items ?? []}
          scroll={{ x: 1080 }}
          locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No founders match these filters." /> }}
          rowSelection={{ selectedRowKeys: chosen, preserveSelectedRowKeys: true, onChange: (keys) => setChosen(keys.map(String).slice(0, 50)) }}
          pagination={{ current: page, pageSize: PAGE_SIZE, total: list.data?.total ?? 0, showSizeChanger: false, showTotal: (n) => count(n, "founder") }}
          onChange={(p, _f, s) => {
            const next = new URLSearchParams(params);
            const one = Array.isArray(s) ? s[0] : s;
            const key = one?.order ? String(one.columnKey) : null;
            if (key) {
              next.set("sort", key);
              next.set("order", one?.order === "descend" ? "desc" : "asc");
            } else {
              next.delete("sort");
              next.delete("order");
            }
            if (p.current && p.current > 1) next.set("page", String(p.current));
            else next.delete("page");
            setParams(next, { replace: true });
          }}
          columns={([
            {
              title: "Founder",
              key: "name",
              sorter: true,
              width: 250,
              render: (_, f) => (
                <div className="founder-cell">
                  <Link to={`/founders/${f.id}`} className="founder-name">
                    {f.name}
                  </Link>
                  <span className="founder-quiet">{f.headline ?? labelOf(o?.roles, f.role)}</span>
                  <span>
                    <StatusTag founder={f} />
                  </span>
                </div>
              ),
            },
            {
              title: "Company",
              key: "company",
              sorter: true,
              render: (_, f) => (
                <div className="founder-cell">
                  <span>
                    {f.company_name ?? "Not known"}
                    {f.website && (
                      <a href={f.website} target="_blank" rel="noreferrer noopener" aria-label={`${f.company_name ?? "Company"} website`}>
                        {" "}
                        <LinkOutlined />
                      </a>
                    )}
                  </span>
                  <span className="founder-quiet">
                    {f.summary ?? (companyLine(f, o) || "Not researched")}
                  </span>
                </div>
              ),
            },
            {
              title: "Based in",
              key: "place",
              width: 150,
              render: (_, f) =>
                placeOf(f) ? (
                  <>
                    {placeOf(f)}
                    {!f.connected && <div className="founder-quiet">Company</div>}
                  </>
                ) : (
                  <span className="founder-quiet">Not known</span>
                ),
            },
            { title: "Contact", key: "reach", width: 150, render: (_, f) => (f.off_limits_reason ? <span className="founder-quiet">Left out</span> : <ReachTag founder={f} />) },
            { title: "Stage", key: "stage", width: 160, render: (_, f) => labelOf(o?.pipeline, f.stage) },
            {
              title: "Priority",
              key: "score",
              sorter: true,
              width: 170,
              render: (_, f) => (
                <div className="founder-cell">
                  <span>
                    <TierTag founder={f} options={o?.tiers} />
                  </span>
                  {f.tier && <span className="founder-quiet">{f.score} of 100</span>}
                </div>
              ),
            },
          ] as TableColumnsType<Founder>).map((c) => ({ ...c, sortOrder: c.key === sort ? (order === "desc" ? ("descend" as const) : ("ascend" as const)) : null }))}
        />
      )}
      <AddFounderModal open={adding} onClose={() => setAdding(false)} />
      <CompareModal ids={comparing ? chosen : []} onClose={() => setComparing(false)} />
    </div>
  );
}
