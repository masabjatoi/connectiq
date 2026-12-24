export interface Pairing {
  id: string;
  secret: string;
  userCode: string;
  approveUrl: string;
  expiresAt: string;
}

/** Everything the extension keeps. The token opens only ConnectIQ's small extension API, and can be revoked there. */
export interface Stored {
  server: string;
  token: string | null;
  tokenExpiresAt: string | null;
  pairing: Pairing | null;
  /** Why the last pairing ended, so the popup can say so instead of silently starting over. */
  ended: "expired" | "revoked" | null;
  lastEventId: number | null;
  notify: boolean;
}

export interface Summary {
  expires_at: string | null;
  linkedin: { configured: boolean; status: string | null; can_publish: boolean };
  overdue: number;
  due_today: number;
  publishing_attention: number;
  next_post: { title: string; scheduled_for: string } | null;
  last_event_id: number;
}

export interface Contact {
  id: string;
  name: string;
  position: string | null;
  company: string | null;
  country: string | null;
  country_state: string | null;
  city: string | null;
  connected_on: string | null;
  last_message_at: string | null;
  last_reply_at: string | null;
}

export type Lookup =
  { found: false } | { found: true; contact: Contact; outreach: { status: string; next_follow_up_on: string | null } | null };

export interface AppEvent {
  id: number;
  kind: string;
  payload: Record<string, unknown>;
}

export type State =
  | { kind: "disconnected"; server: string; ended: Stored["ended"] }
  | { kind: "pairing"; server: string; userCode: string; approveUrl: string; expiresAt: string }
  | { kind: "connected"; server: string; summary: Summary }
  | { kind: "unreachable"; server: string; message: string };

export type Request =
  | { type: "state" }
  | { type: "pair" }
  | { type: "collect" }
  | { type: "cancelPairing" }
  | { type: "disconnect" }
  | { type: "setServer"; server: string }
  | { type: "settings" }
  | { type: "setNotify"; notify: boolean }
  | { type: "lookup"; url: string }
  | { type: "note"; contactId: string; text: string }
  | { type: "save"; url: string; notes: string };

export type Reply<T> = { ok: true; value: T } | { ok: false; code: string; message: string };
