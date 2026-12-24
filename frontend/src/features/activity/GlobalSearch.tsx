import { SearchOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { AutoComplete, Input, Space, Tag, Typography } from "antd";
import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { api } from "../../api/client";
import { localDate } from "../../lib/dates";
import { useDebounced } from "../../lib/useDebounced";
import { recordLink } from "./links";

/** The search box in the header: people, companies, conversations, notes, opportunities and saved posts. */
export function GlobalSearch() {
  const navigate = useNavigate();
  const location = useLocation();
  const today = localDate();
  const [text, setText] = useState("");
  // On the results page the box shows what was searched, so it can be refined in place.
  const searched = location.pathname === "/search" ? (new URLSearchParams(location.search).get("q") ?? "") : null;
  useEffect(() => {
    if (searched !== null) setText(searched);
  }, [searched]);
  const q = useDebounced(text.trim(), 250);
  const res = useQuery({ queryKey: ["search", "quick", q], queryFn: () => api.search(today, q, 4), enabled: q.length >= 2 });
  const options = (res.data?.groups ?? [])
    .filter((g) => g.hits.length)
    .map((g) => ({
      label: (
        <Space style={{ width: "100%", justifyContent: "space-between" }}>
          <Typography.Text strong>{g.type === "contact" && res.data?.interpreted_as ? res.data.interpreted_as : g.label}</Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {g.total}
          </Typography.Text>
        </Space>
      ),
      options: g.hits.map((h) => ({
        value: `${h.type}:${h.id}:${h.contact_id ?? ""}`,
        label: (
          <Space direction="vertical" size={0}>
            <Space size={4}>
              <Typography.Text>{h.title}</Typography.Text>
              {h.status_label && <Tag style={{ fontSize: 11 }}>{h.status_label}</Tag>}
            </Space>
            {(h.subtitle || h.snippet) && (
              <Typography.Text type="secondary" style={{ fontSize: 12 }} ellipsis>
                {h.subtitle ?? h.snippet}
              </Typography.Text>
            )}
          </Space>
        ),
      })),
    }));
  const all = () => {
    if (text.trim().length >= 2) navigate(`/search?q=${encodeURIComponent(text.trim())}`);
  };
  return (
    <AutoComplete
      style={{ width: "100%", maxWidth: 420 }}
      value={text}
      options={options}
      onChange={setText}
      onSelect={(v: string) => {
        const [type, id, contactId] = v.split(":");
        setText("");
        navigate(recordLink(type ?? "activity", id ?? "", contactId || null));
      }}
      popupMatchSelectWidth={Math.min(420, window.innerWidth - 24)}
      notFoundContent={q.length >= 2 && !res.isFetching ? "Nothing found" : null}
    >
      <Input prefix={<SearchOutlined />} placeholder="Search everything" allowClear onPressEnter={all} />
    </AutoComplete>
  );
}
