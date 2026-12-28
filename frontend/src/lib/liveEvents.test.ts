import { describe, expect, it } from "vitest";

import { noticeFor, parseEvent, staleKeys } from "./liveEvents";

const event = (kind: string, payload = {}) => parseEvent(JSON.stringify({ id: 1, kind, payload, at: "2026-12-23T10:00:00Z" }))!;

describe("live events", () => {
  it("refreshes what the change touched", () => {
    expect(staleKeys("publication.published")).toContain("content");
    expect(staleKeys("outreach.updated")).toContain("inbox");
    expect(staleKeys("outreach.updated")).toContain("founders");
    expect(staleKeys("something.new" as never)).toEqual([]);
  });
  it("interrupts only for what needs you or what you're waiting for", () => {
    expect(noticeFor(event("publication.failed", { title: "Hello", post_id: "p1" }))).toMatchObject({ type: "error", text: "Hello", to: "/content?open=p1" });
    expect(noticeFor(event("publication.published"))?.type).toBe("success");
    for (const quiet of ["publication.scheduled", "publication.publishing", "activity.saved", "outreach.updated", "linkedin.checked"]) {
      expect(noticeFor(event(quiet))).toBeNull();
    }
  });
  it("ignores what it can't read", () => {
    expect(parseEvent("not json")).toBeNull();
    expect(parseEvent('{"last_id": 4}')).toBeNull();
  });
});
