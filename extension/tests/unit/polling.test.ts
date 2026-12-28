import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { State } from "../../src/lib/types";
import { pollPairing } from "../../src/lib/ui";

const PAIRING: State = {
  kind: "pairing",
  server: "http://localhost:8080",
  userCode: "AAAA-BBBB",
  approveUrl: "http://localhost:8080/x",
  expiresAt: "2030-01-01T00:00:00Z",
};
const DONE: State = { kind: "disconnected", server: "http://localhost:8080", ended: null };
const sendMessage = vi.fn();

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("chrome", { runtime: { sendMessage } });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  sendMessage.mockReset();
});

it("shows the answer once, and nothing after it", async () => {
  sendMessage.mockResolvedValue({ ok: true, value: DONE });
  const refresh = vi.fn();
  pollPairing(PAIRING, refresh);
  await vi.advanceTimersByTimeAsync(60_000);
  expect(refresh.mock.calls).toEqual([[DONE]]);
});

it("asks again when an answer never comes", async () => {
  sendMessage.mockReturnValue(new Promise(() => undefined));
  const refresh = vi.fn();
  pollPairing(PAIRING, refresh);
  await vi.advanceTimersByTimeAsync(22_000);
  expect(refresh).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(2_000);
  expect(refresh.mock.calls).toEqual([[PAIRING]]); // the page draws again, which starts the next poll
});

it("stays quiet once the page has moved on", async () => {
  sendMessage.mockReturnValue(new Promise(() => undefined));
  const refresh = vi.fn();
  const stop = pollPairing(PAIRING, refresh);
  await vi.advanceTimersByTimeAsync(5_000);
  stop();
  await vi.advanceTimersByTimeAsync(60_000);
  expect(refresh).not.toHaveBeenCalled();
});
