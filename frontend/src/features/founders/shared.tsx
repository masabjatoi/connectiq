import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App as AntApp, Tag, Tooltip } from "antd";

import { ApiError, api } from "../../api/client";
import type { Founder, FounderDetail, FounderOptions, FounderStatus, Option, Reach } from "./types";
import "./founders.css";

export interface PanelProps {
  f: FounderDetail;
  o: FounderOptions | undefined;
}

export const labelOf = (options: Option[] | undefined, key: string | null | undefined): string =>
  options?.find((o) => o.key === key)?.label ?? key ?? "";

export const choices = (options: Option[] | undefined) => (options ?? []).map((o) => ({ value: o.key, label: o.label }));

export function useFounderOptions() {
  return useQuery({ queryKey: ["founders", "options"], queryFn: api.founderOptions, staleTime: 60_000 });
}

/** One founder's record. While research is waiting or running it is read again every few seconds. */
export function useFounder(id: string) {
  return useQuery({
    queryKey: ["founders", "one", id],
    queryFn: () => api.founder(id),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data?.research_status === "queued" ? 5000 : false),
  });
}

export const day = (v: { format: (f: string) => string } | null | undefined) => (v ? v.format("YYYY-MM-DD") : null);

/** An empty text box means "nothing", not "". */
export const tidy = <T extends object>(v: T): T =>
  Object.fromEntries(Object.entries(v).map(([k, x]) => [k, x === "" || x === undefined ? null : x])) as T;

export const errorText = (e: unknown, fallback = "That couldn't be saved.") => (e instanceof ApiError ? e.message : fallback);

/** Change one founder: the answer is the whole record, so the page shows it at once and every list reloads. */
export function useFounderChange<V>(run: (value: V) => Promise<FounderDetail>, done?: string, after?: () => void) {
  const client = useQueryClient();
  const { message } = AntApp.useApp();
  return useMutation({
    mutationFn: run,
    onSuccess: (d) => {
      client.setQueryData(["founders", "one", d.id], d);
      void client.invalidateQueries({ queryKey: ["founders"] });
      if (done) message.success(done);
      after?.();
    },
    onError: (e) => message.error(errorText(e)),
  });
}

const STATUS: Record<FounderStatus, { color?: string; label: string }> = {
  confirmed: { color: "green", label: "Confirmed founder" },
  claimed: { color: "gold", label: "Not checked" },
  potential: { label: "Possible founder" },
  not_founder: { label: "Not a founder" },
};

export function StatusTag({ founder }: { founder: Founder }) {
  const s = STATUS[founder.status];
  return (
    <Tooltip title={founder.status_reason}>
      <Tag color={s.color}>{s.label}</Tag>
    </Tooltip>
  );
}

const TIER_COLOR: Record<number, string> = { 1: "blue", 2: "geekblue" };

export function TierTag({ founder, options }: { founder: Founder; options?: Option[] }) {
  if (!founder.tier) return <span className="founder-quiet">Research first</span>;
  return <Tag color={TIER_COLOR[founder.tier]}>{labelOf(options, String(founder.tier))}</Tag>;
}

export const REACH: Record<Reach, string> = {
  not_connected: "Not connected",
  blocked: "Do not contact",
  waiting: "No answer yet",
  your_turn: "Your turn to answer",
  talked: "Already contacted",
  open: "Not contacted yet",
};

export function ReachTag({ founder }: { founder: Founder }) {
  const color = { blocked: "red", waiting: "orange", your_turn: "blue" }[founder.reach as string];
  return (
    <Tooltip title={founder.reach_note}>
      <Tag color={color}>{REACH[founder.reach]}</Tag>
    </Tooltip>
  );
}

/** Where a connection lives. For someone outside the network, where their company is based: say which with `placeKind`. */
export const placeOf = (f: Pick<Founder, "city" | "country">) => [f.city, f.country].filter(Boolean).join(", ");
export const placeKind = (f: Pick<Founder, "connected">) => (f.connected ? "Lives in" : "Company based in");

/** What kind of company it is. An industry nobody checked is shown as the guess it is. */
export function companyLine(f: Founder, o: FounderOptions | undefined): string {
  const industry = f.industry && (f.industry_checked ? f.industry : `${f.industry} (guess)`);
  return [labelOf(o?.venture_types, f.venture_type), labelOf(o?.company_stages, f.company_stage), industry].filter(Boolean).join(" · ");
}

export const WHO: Record<string, string> = { user: "you", agent: "the research agent", assistant: "your assistant" };
