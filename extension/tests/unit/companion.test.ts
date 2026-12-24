import { beforeEach, describe, expect, it } from "vitest";

import { Companion } from "../../src/lib/companion";
import type { Stored, Summary } from "../../src/lib/types";

const NOW = Date.parse("2026-12-23T12:00:00Z");
const SUMMARY: Summary = {
  expires_at: null,
  linkedin: { configured: false, status: null, can_publish: false },
  overdue: 1,
  due_today: 2,
  publishing_attention: 0,
  next_post: null,
  last_event_id: 7,
};
const PAIRING = {
  pairing_id: "p1",
  secret: "the-secret",
  user_code: "BCDF-2345",
  approve_url: "http://localhost:8080/integrations?pair=p1",
  expires_at: "2026-12-23T12:10:00Z",
};

type Answer = { status?: number; json?: unknown } | Error;
let saved: Partial<Stored>;
let calls: { url: string; init: RequestInit }[];
let answers: Record<string, Answer | Answer[]>;
let companion: Companion;

/** `answers` is keyed by "METHOD /path"; a list is used up one by one. */
const fakeFetch = (async (input: string, init: RequestInit) => {
  calls.push({ url: input, init });
  const path = new URL(input).pathname.replace("/api/v1/extension", "");
  const found = answers[`${init.method} ${path}`];
  const answer = Array.isArray(found) ? found.shift() : found;
  if (!answer) throw new Error(`unexpected call: ${init.method} ${path}`);
  if (answer instanceof Error) throw answer;
  const status = answer.status ?? 200;
  return new Response(status === 204 ? null : JSON.stringify(answer.json ?? {}), { status });
}) as typeof fetch;

const refusal = (status: number, code: string) => ({ status, json: { error: { code, message: `Refused: ${code}` } } });
const header = (i: number, name: string) => (calls[i]!.init.headers as Record<string, string>)[name];

beforeEach(() => {
  saved = {};
  calls = [];
  answers = {};
  companion = new Companion({
    store: { get: async () => ({ ...saved }), set: async (v) => void Object.assign(saved, v) },
    fetch: fakeFetch,
    now: () => NOW,
    name: "Chrome on Windows",
    version: "1.0.0",
  });
});

describe("pairing", () => {
  it("shows the code, waits for approval, then keeps the token and drops the secret", async () => {
    answers = {
      "POST /pairings": { status: 201, json: PAIRING },
      "POST /pairings/p1/token": [
        { json: { status: "pending", token: null, expires_at: null } },
        { json: { status: "active", token: "tok", expires_at: "2027-03-23T12:00:00Z" } },
      ],
      "GET /status": { json: SUMMARY },
    };
    expect(await companion.pair()).toMatchObject({ kind: "pairing", userCode: "BCDF-2345" });
    expect(header(0, "Authorization")).toBeUndefined();
    expect((await companion.collect()).kind).toBe("pairing");
    expect((await companion.collect()).kind).toBe("connected");
    expect(saved).toMatchObject({ token: "tok", pairing: null });
    expect(header(3, "Authorization")).toBe("Bearer tok");
  });

  it("asks once when the popup and the background check at the same moment", async () => {
    saved = { pairing: { id: "p1", secret: "s", userCode: "c", approveUrl: "http://x", expiresAt: PAIRING.expires_at } };
    answers = {
      "POST /pairings/p1/token": [{ json: { status: "active", token: "tok", expires_at: null } }],
      "GET /status": { json: SUMMARY },
    };
    const both = await Promise.all([companion.collect(), companion.collect()]);
    expect(both.map((s) => s.kind)).toEqual(["connected", "connected"]);
    expect(calls.filter((c) => c.url.endsWith("/token"))).toHaveLength(1);
  });

  it("starts over when the request expired or was refused", async () => {
    saved = { pairing: { id: "p1", secret: "s", userCode: "c", approveUrl: "http://x", expiresAt: PAIRING.expires_at } };
    answers = { "POST /pairings/p1/token": refusal(404, "extension.pairing_gone") };
    expect((await companion.collect()).kind).toBe("disconnected");
    saved = { pairing: { id: "p1", secret: "s", userCode: "c", approveUrl: "http://x", expiresAt: "2026-12-23T11:59:00Z" } };
    expect((await companion.state()).kind).toBe("disconnected");
  });

  it("refuses to open anything but a web address", async () => {
    answers = { "POST /pairings": { status: 201, json: { ...PAIRING, approve_url: "javascript:alert(1)" } } };
    await expect(companion.pair()).rejects.toThrow(/can't be opened/);
  });
});

describe("connection health", () => {
  beforeEach(() => {
    saved = { token: "tok" };
  });

  it.each([
    ["extension.expired", "expired"],
    ["extension.not_paired", "revoked"],
  ])("forgets the token and says why after %s", async (code, ended) => {
    answers = { "GET /status": refusal(401, code) };
    expect(await companion.state()).toMatchObject({ kind: "disconnected", ended });
    expect(saved.token).toBeNull();
  });

  it("stays paired while ConnectIQ is off, and recovers", async () => {
    answers = { "GET /status": [new TypeError("Failed to fetch"), { json: SUMMARY }] };
    expect((await companion.state()).kind).toBe("unreachable");
    expect(saved.token).toBe("tok");
    expect((await companion.state()).kind).toBe("connected");
  });

  it("disconnects here even when ConnectIQ can't be told, and says so", async () => {
    answers = { "POST /disconnect": new TypeError("Failed to fetch") };
    expect(await companion.disconnect()).toEqual({ told: false });
    expect(saved.token).toBeNull();
  });

  it("never sends the token of one server to another", async () => {
    answers = { "POST /disconnect": { status: 204 } };
    await companion.setServer("https://crm.example.com/anything");
    expect(saved).toMatchObject({ server: "https://crm.example.com", token: null });
    expect(calls.map((c) => new URL(c.url).origin)).toEqual(["http://localhost:8080"]);
    await expect(companion.setServer("https://www.linkedin.com")).rejects.toThrow(/That's LinkedIn/);
  });
});

describe("using it", () => {
  beforeEach(() => {
    saved = { token: "tok" };
  });

  it("sends only the profile's address, without its query, and never cookies", async () => {
    answers = { "GET /lookup": { json: { found: false } } };
    await companion.lookup("https://www.linkedin.com/in/someone/details/?trk=secret&session=1");
    expect(new URL(calls[0]!.url).searchParams.get("profile_url")).toBe("https://www.linkedin.com/in/someone");
    expect(calls[0]!.init.credentials).toBe("omit");
    expect(header(0, "X-Requested-With")).toBe("ConnectIQ");
  });

  it("refuses pages that aren't a profile or a post before calling anyone", async () => {
    await expect(companion.lookup("https://example.com/in/someone")).rejects.toThrow();
    await expect(companion.save("https://www.linkedin.com/in/someone", "")).rejects.toThrow();
    expect(calls).toHaveLength(0);
  });

  it("announces only what happened after connecting, once", async () => {
    answers = { "GET /events": { json: { events: [{ id: 9, kind: "publication.published", payload: {} }], last_id: 9 } } };
    expect(await companion.news(SUMMARY)).toEqual([]);
    expect(await companion.news({ ...SUMMARY, last_event_id: 9 })).toHaveLength(1);
    expect(await companion.news({ ...SUMMARY, last_event_id: 9 })).toEqual([]);
  });
});
