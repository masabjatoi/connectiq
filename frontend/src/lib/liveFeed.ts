import type { AppEvent } from "../api/types";
import { API_BASE, API_CREDENTIALS } from "./apiBase";
import { parseEvent } from "./liveEvents";

type Shared = { event: AppEvent } | { position: number } | "position?";

/**
 * Follows your account's changes with one connection for the whole browser, however many tabs are open.
 *
 * A browser allows six connections to a site, and a live connection keeps one for good: one per tab would leave the
 * seventh tab waiting forever. So the tab holding a Web Lock connects and passes changes on, and when it closes the
 * lock goes to another tab, which carries on after the last change it saw. The lock and the channel are named after
 * the account, so a tab never hears another account's changes.
 */
export function followChanges(userId: string, onChange: (event: AppEvent) => void): () => void {
  const name = `connectiq-changes-${userId}`;
  const channel = new BroadcastChannel(name);
  const waiting = new AbortController();
  let source: EventSource | null = null;
  let release: (() => void) | null = null;
  let last = 0;

  const share = (message: Shared) => channel.postMessage(message);
  const take = (event: AppEvent) => {
    if (event.id <= last) return;
    last = event.id;
    onChange(event);
  };

  const connect = () => {
    source = new EventSource(`${API_BASE}/events/stream${last ? `?after=${last}` : ""}`, { withCredentials: API_CREDENTIALS === "include" });
    source.addEventListener("ready", (m) => {
      last = Math.max(last, Number((m as MessageEvent<string>).lastEventId) || 0);
      share({ position: last });
    });
    source.addEventListener("change", (m) => {
      const event = parseEvent((m as MessageEvent<string>).data);
      if (!event) return;
      take(event);
      share({ event });
    });
  };

  channel.onmessage = ({ data }: MessageEvent<Shared>) => {
    if (data === "position?") {
      if (source && last) share({ position: last });
    } else if ("event" in data) take(data.event);
    else last = Math.max(last, data.position);
  };
  share("position?");

  // Browsers offer locks only on https and localhost. Elsewhere each tab connects by itself.
  if (!navigator.locks) connect();
  else
    navigator.locks
      .request(name, { signal: waiting.signal }, () => {
        connect();
        return new Promise<void>((done) => (release = done));
      })
      .catch((e: unknown) => {
        if (!waiting.signal.aborted) throw e; // aborted: this page stopped following before its turn came
      });

  return () => {
    waiting.abort();
    source?.close();
    release?.();
    channel.close();
  };
}
