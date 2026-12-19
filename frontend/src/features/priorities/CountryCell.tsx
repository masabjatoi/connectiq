import { LinkOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Popover, Select, Space, Typography } from "antd";
import { useState } from "react";

import { ApiError, api } from "../../api/client";
import type { RankedContact } from "../../api/types";

/** The person's country, or a quick way to record it once you've looked at their profile yourself. */
export function CountryCell({ row }: { row: RankedContact }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState<string | undefined>();
  const options = useQuery({ queryKey: ["enrichment-options"], queryFn: api.enrichmentOptions, staleTime: Infinity, enabled: open });
  const save = useMutation({
    mutationFn: (country: string) => api.addFact(row.contact_id, { field: "country", value: country, note: "Set from Daily Priorities" }),
    onSuccess: () => {
      setOpen(false);
      qc.invalidateQueries({ queryKey: ["ranking"] });
      message.success("Country saved. Re-rank to use it in the scores.");
    },
    onError: (e) => message.error(e instanceof ApiError ? e.message : "That couldn't be saved."),
  });
  if (row.country) return <span>{row.country}</span>;
  return (
    <Popover
      open={open}
      onOpenChange={setOpen}
      trigger="click"
      title="Where is this person?"
      content={
        <Space direction="vertical" style={{ width: 240 }}>
          {row.profile_url && (
            <a href={row.profile_url} target="_blank" rel="noreferrer noopener">
              <LinkOutlined /> Open their profile to check
            </a>
          )}
          <Select
            showSearch
            autoFocus
            // Keep the list inside the popover, so picking a country doesn't count as a click outside it.
            getPopupContainer={(node: HTMLElement) => node.parentElement ?? document.body}
            placeholder="Country"
            value={value}
            onChange={setValue}
            loading={options.isPending}
            options={(options.data?.countries ?? []).map((c) => ({ value: c, label: c }))}
            style={{ width: "100%" }}
          />
          <Button type="primary" size="small" disabled={!value} loading={save.isPending} onClick={() => value && save.mutate(value)}>
            Save as verified by me
          </Button>
        </Space>
      }
    >
      <Button type="link" size="small" style={{ padding: 0 }}>
        <Typography.Text type="secondary">Unknown</Typography.Text>&nbsp;Add
      </Button>
    </Popover>
  );
}
