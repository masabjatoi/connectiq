/**
 * The extension's one place that talks to ConnectIQ and holds its token. The popup and settings pages only send it
 * messages. Storage and fetch are passed in, so all of this runs in tests without a browser.
 */
import type { AppEvent, Lookup, Pairing, State, Stored, Summary } from "./types";
import { DEFAULT_SERVER, parseServer, placeOf } from "./urls";

export interface Store {
  get(): Promise<Partial<Stored>>;
  set(values: Partial<Stored>): Promise<void>;
}

export interface Deps {
  store: Store;
  fetch: typeof fetch;
  now: () => number;
  /** How this browser is named in ConnectIQ's list, and the extension's version. */
  name: string;
  version: string;
}

export class CompanionError extends Error {
  constructor(
    readonly code: string,
    message: string,
    readonly status = 0,
  ) {
    super(message);
  }
}

const TIMEOUT_MS = 15_000;
const EMPTY: Stored = {
  server: DEFAULT_SERVER,
  token: null,
  tokenExpiresAt: null,
  pairing: null,
  ended: null,
  lastEventId: null,
  notify: true,
};

/** Your own calendar day: "due today" means your today, not the server's. */
export function localDay(ms: number): string {
  const d = new Date(ms);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

export class Companion {
  private collecting: Promise<State> | null = null;

  constructor(private readonly deps: Deps) {}

  async stored(): Promise<Stored> {
    return { ...EMPTY, ...(await this.deps.store.get()) };
  }

  private async call<T>(method: string, path: string, options: { json?: unknown; auth?: boolean } = {}): Promise<T> {
    const s = await this.stored();
    const headers: Record<string, string> = { "X-Requested-With": "ConnectIQ" };
    if (options.json !== undefined) headers["Content-Type"] = "application/json";
    if (options.auth !== false) {
      if (!s.token) throw new CompanionError("extension.not_paired", "Connect this browser to ConnectIQ first.", 401);
      headers.Authorization = `Bearer ${s.token}`;
    }
    let response: Response;
    try {
      response = await this.deps.fetch(`${s.server}/api/v1/extension${path}`, {
        method,
        headers,
        body: options.json === undefined ? undefined : JSON.stringify(options.json),
        credentials: "omit", // never your ConnectIQ session: only this browser's own token
        redirect: "error",
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
    } catch {
      throw new CompanionError("unreachable", `ConnectIQ can't be reached at ${s.server}. Check that it's running.`);
    }
    if (response.status === 204) return undefined as T;
    let data: unknown;
    try {
      data = await response.json();
    } catch {
      throw new CompanionError("unreachable", `Something other than ConnectIQ answered at ${s.server}.`, response.status);
    }
    if (response.ok) return data as T;
    const error = (data as { error?: { code?: string; message?: string } }).error;
    const code = error?.code ?? `http.${response.status}`;
    // The server ended this pairing: forget the useless token and say why.
    if (response.status === 401 && options.auth !== false) await this.forget(code === "extension.expired" ? "expired" : "revoked", s.token);
    throw new CompanionError(code, error?.message ?? "ConnectIQ couldn't do that. Try again.", response.status);
  }

  /** `token` guards against a late answer to an old token removing a newer pairing. */
  private async forget(ended: Stored["ended"], token: string | null): Promise<void> {
    if ((await this.stored()).token !== token) return;
    await this.deps.store.set({ token: null, tokenExpiresAt: null, lastEventId: null, pairing: null, ended });
  }

  async state(): Promise<State> {
    const s = await this.stored();
    if (!s.token) {
      const p = s.pairing;
      if (p && Date.parse(p.expiresAt) > this.deps.now())
        return { kind: "pairing", server: s.server, userCode: p.userCode, approveUrl: p.approveUrl, expiresAt: p.expiresAt };
      return { kind: "disconnected", server: s.server, ended: s.ended };
    }
    try {
      const summary = await this.call<Summary>("GET", `/status?today=${localDay(this.deps.now())}`);
      return { kind: "connected", server: s.server, summary };
    } catch (e) {
      const error = e as CompanionError;
      if (error.status === 401) return this.state(); // forgotten above; now says "disconnected" and why
      return { kind: "unreachable", server: s.server, message: error.message };
    }
  }

  async pair(): Promise<State> {
    const r = await this.call<{ pairing_id: string; secret: string; user_code: string; approve_url: string; expires_at: string }>(
      "POST",
      "/pairings",
      { json: { name: this.deps.name, version: this.deps.version }, auth: false },
    );
    if (!/^https?:\/\//.test(r.approve_url)) throw new CompanionError("bad_answer", "ConnectIQ gave an address that can't be opened.");
    const pairing: Pairing = {
      id: r.pairing_id,
      secret: r.secret,
      userCode: r.user_code,
      approveUrl: r.approve_url,
      expiresAt: r.expires_at,
    };
    await this.deps.store.set({ pairing, ended: null });
    return this.state();
  }

  /** Has it been approved? The token is handed out once, so overlapping questions share one answer. */
  collect(): Promise<State> {
    this.collecting ??= this.collectOnce().finally(() => {
      this.collecting = null;
    });
    return this.collecting;
  }

  private async collectOnce(): Promise<State> {
    const { pairing, token } = await this.stored();
    if (token || !pairing) return this.state();
    try {
      const r = await this.call<{ status: string; token: string | null; expires_at: string | null }>(
        "POST",
        `/pairings/${pairing.id}/token`,
        { json: { secret: pairing.secret }, auth: false },
      );
      if (r.token)
        await this.deps.store.set({ token: r.token, tokenExpiresAt: r.expires_at, pairing: null, ended: null, lastEventId: null });
    } catch (e) {
      const error = e as CompanionError;
      if (error.status === 404 || error.status === 409) await this.deps.store.set({ pairing: null });
      else if (error.code !== "unreachable") throw error;
    }
    return this.state();
  }

  async cancelPairing(): Promise<State> {
    await this.deps.store.set({ pairing: null });
    return this.state();
  }

  /** Forgets the token here even if the server can't be told. Then `told` is false: revoke it in ConnectIQ. */
  async disconnect(): Promise<{ told: boolean }> {
    let told = true;
    try {
      await this.call("POST", "/disconnect");
    } catch (e) {
      told = (e as CompanionError).status === 401;
    }
    await this.deps.store.set({ token: null, tokenExpiresAt: null, pairing: null, lastEventId: null, ended: null });
    return { told };
  }

  /** Another server means another account: the token for the old one is never sent there. */
  async setServer(input: string): Promise<State> {
    const parsed = parseServer(input);
    if ("problem" in parsed) throw new CompanionError("bad_server", parsed.problem);
    const s = await this.stored();
    if (parsed.origin !== s.server) {
      if (s.token) await this.disconnect();
      await this.deps.store.set({ server: parsed.origin, pairing: null, ended: null });
    }
    return this.state();
  }

  async lookup(url: string): Promise<Lookup> {
    const place = placeOf(url);
    if (place.kind !== "profile") throw new CompanionError("not_a_profile", "This isn't a LinkedIn profile.");
    return this.call<Lookup>("GET", `/lookup?profile_url=${encodeURIComponent(place.url)}`);
  }

  async note(contactId: string, text: string): Promise<void> {
    await this.call("POST", "/notes", { json: { contact_id: contactId, text } });
  }

  async save(url: string, notes: string): Promise<void> {
    const place = placeOf(url);
    if (place.kind !== "post") throw new CompanionError("not_a_post", "This isn't a LinkedIn post.");
    await this.call("POST", "/saved", { json: { url: place.url, notes: notes.trim() || null } });
  }

  /** What's new since last time. The first look only sets the starting point, so old news is never announced. */
  async news(summary: Summary): Promise<AppEvent[]> {
    const { lastEventId } = await this.stored();
    if (lastEventId === null) {
      await this.deps.store.set({ lastEventId: summary.last_event_id });
      return [];
    }
    if (summary.last_event_id <= lastEventId) return [];
    const r = await this.call<{ events: AppEvent[]; last_id: number }>("GET", `/events?after=${lastEventId}`);
    await this.deps.store.set({ lastEventId: r.last_id });
    return r.events;
  }
}
