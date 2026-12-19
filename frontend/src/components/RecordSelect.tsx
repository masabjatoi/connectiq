import { useQuery } from "@tanstack/react-query";
import { Select } from "antd";
import { useState } from "react";

import { api } from "../api/client";
import type { Ref } from "../api/types";
import { localDate } from "../lib/dates";

type Kind = "contact" | "company" | "opportunity";

async function find(kind: Kind, q: string): Promise<{ value: string; label: string }[]> {
  if (kind === "contact") {
    const page = await api.contacts({ q, page_size: 10 });
    return page.items.map((c) => ({ value: c.id, label: [c.full_name, c.company_name].filter(Boolean).join(" · ") }));
  }
  if (kind === "company") {
    const page = await api.companyList({ q, page: 1, pageSize: 10 });
    return page.items.map((c) => ({ value: c.id, label: c.name }));
  }
  const page = await api.opportunities(localDate(), { q, page_size: 10 });
  return page.items.map((o) => ({ value: o.id, label: [o.title, o.company_name].filter(Boolean).join(" · ") }));
}

const PLACEHOLDER: Record<Kind, string> = {
  contact: "Search your contacts",
  company: "Search companies",
  opportunity: "Search opportunities",
};

/** Pick one of your contacts, companies or opportunities by name. `current` names the record already chosen. */
export function RecordSelect({
  kind,
  value,
  current,
  onChange,
  width = 280,
}: {
  kind: Kind;
  value?: string | null;
  current?: Ref | null;
  onChange?: (id: string | null) => void;
  width?: number | string;
}) {
  const [q, setQ] = useState("");
  const found = useQuery({
    queryKey: ["record-select", kind, q],
    queryFn: () => find(kind, q),
    enabled: q.trim().length >= 2,
  });
  const options = [...(found.data ?? [])];
  if (current && value === current.id && !options.some((o) => o.value === current.id)) {
    options.unshift({ value: current.id, label: current.name });
  }
  return (
    <Select
      showSearch
      allowClear
      value={value ?? undefined}
      placeholder={PLACEHOLDER[kind]}
      style={{ width }}
      filterOption={false}
      onSearch={setQ}
      loading={found.isFetching}
      notFoundContent={q.trim().length < 2 ? "Type at least two letters" : "No match"}
      options={options}
      onChange={(v: string | undefined) => onChange?.(v ?? null)}
    />
  );
}
