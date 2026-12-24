import { readdirSync, readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { badgeFor, noticeFor } from "../../src/lib/notices";
import type { State } from "../../src/lib/types";
import { parseServer, placeOf } from "../../src/lib/urls";

const manifest = JSON.parse(readFileSync("static/manifest.json", "utf8"));

describe("what the extension is allowed to do", () => {
  it("asks for the four permissions it uses and nothing that reads browsing or cookies", () => {
    expect(manifest.permissions.sort()).toEqual(["activeTab", "alarms", "notifications", "storage"]);
  });
  it("never runs on a page: no content scripts, no script injection, no standing access to LinkedIn", () => {
    expect(manifest.content_scripts).toBeUndefined();
    expect(manifest.externally_connectable).toBeUndefined();
    expect(manifest.host_permissions).toEqual(["http://localhost:8080/*"]);
    const source = readdirSync("src", { recursive: true, encoding: "utf8" })
      .filter((f) => f.endsWith(".ts"))
      .map((f) => readFileSync(`src/${f}`, "utf8"))
      .join("\n");
    for (const banned of ["chrome.scripting", "chrome.cookies", "executeScript", "innerHTML", "document.cookie", "eval("])
      expect(source).not.toContain(banned);
  });
});

describe("addresses", () => {
  it("accepts https anywhere and http only on this computer", () => {
    expect(parseServer(" https://crm.example.com/x ")).toEqual({ origin: "https://crm.example.com" });
    expect(parseServer("http://localhost:8080")).toEqual({ origin: "http://localhost:8080" });
    expect(parseServer("http://crm.example.com")).toHaveProperty("problem");
    expect(parseServer("https://linkedin.com")).toHaveProperty("problem");
    expect(parseServer("nonsense")).toHaveProperty("problem");
  });
  it("recognises profiles and posts only on the real LinkedIn", () => {
    expect(placeOf("https://www.linkedin.com/in/a-b/?x=1")).toEqual({ kind: "profile", url: "https://www.linkedin.com/in/a-b" });
    expect(placeOf("https://pk.linkedin.com/in/a-b")).toMatchObject({ kind: "profile" });
    expect(placeOf("https://www.linkedin.com/feed/update/urn:li:activity:1/?a=b")).toEqual({
      kind: "post",
      url: "https://www.linkedin.com/feed/update/urn:li:activity:1/",
    });
    for (const other of [
      "https://notlinkedin.com/in/a",
      "https://linkedin.com.evil.test/in/a",
      "https://www.linkedin.com/feed/",
      undefined,
    ])
      expect(placeOf(other)).toEqual({ kind: "other" });
  });
});

describe("badge and notifications", () => {
  const summary = {
    expires_at: null,
    linkedin: { configured: true, status: "connected", can_publish: true },
    overdue: 1,
    due_today: 2,
    publishing_attention: 1,
    next_post: null,
    last_event_id: 1,
  };
  it("counts what needs you, and shows ! when something's wrong", () => {
    expect(badgeFor({ kind: "connected", server: "", summary })).toBe("4");
    expect(badgeFor({ kind: "connected", server: "", summary: { ...summary, overdue: 500 } })).toBe("99+");
    expect(badgeFor({ kind: "unreachable", server: "", message: "" })).toBe("!");
    expect(badgeFor({ kind: "disconnected", server: "", ended: "expired" })).toBe("!");
    expect(badgeFor({ kind: "disconnected", server: "", ended: null } as State)).toBe("");
  });
  it("notifies only about outcomes, with a link inside ConnectIQ", () => {
    const n = noticeFor({ id: 1, kind: "publication.failed", payload: { title: "Hi", post_id: "a/../b" } });
    expect(n).toMatchObject({ message: "Hi", path: "/content?open=a%2F..%2Fb" });
    expect(noticeFor({ id: 1, kind: "activity.saved", payload: {} })).toBeNull();
  });
});
