import { Companion, CompanionError } from "./lib/companion";
import { badgeFor, noticeFor } from "./lib/notices";
import type { Reply, Request, State } from "./lib/types";

const CHECK = "check";
const CHECK_MINUTES = 1;

const companion = new Companion({
  store: {
    get: () => chrome.storage.local.get(null),
    set: (values) => chrome.storage.local.set(values),
  },
  fetch: (input, init) => fetch(input, init),
  now: Date.now,
  name: browserName(),
  version: chrome.runtime.getManifest().version,
});

function browserName(): string {
  const os = /Windows/.test(navigator.userAgent) ? "Windows" : /Mac OS/.test(navigator.userAgent) ? "Mac" : "Linux";
  return `${/Edg\//.test(navigator.userAgent) ? "Edge" : "Chrome"} on ${os}`;
}

async function handle(r: Request): Promise<unknown> {
  switch (r.type) {
    case "state":
      return show(await companion.state());
    case "pair":
      return companion.pair();
    case "collect":
      return show(await companion.collect());
    case "cancelPairing":
      return companion.cancelPairing();
    case "disconnect": {
      const result = await companion.disconnect();
      await show(await companion.state());
      return result;
    }
    case "setServer":
      return show(await companion.setServer(r.server));
    case "settings": {
      const s = await companion.stored();
      return { server: s.server, notify: s.notify };
    }
    case "setNotify":
      return chrome.storage.local.set({ notify: r.notify });
    case "lookup":
      return companion.lookup(r.url);
    case "note":
      return companion.note(r.contactId, r.text);
    case "save":
      return companion.save(r.url, r.notes);
  }
}

async function show(state: State): Promise<State> {
  const text = badgeFor(state);
  await chrome.action.setBadgeBackgroundColor({ color: text === "!" ? "#b54708" : "#1f5fbf" });
  await chrome.action.setBadgeText({ text });
  return state;
}

async function check(): Promise<void> {
  const state = await show(await companion.collect());
  if (state.kind !== "connected") return;
  const events = await companion.news(state.summary);
  if (!(await companion.stored()).notify) return;
  for (const event of events) {
    const notice = noticeFor(event);
    if (!notice) continue;
    // The path travels in the id: the service worker may have been restarted by the time you click.
    await chrome.notifications.create(`${event.id}|${notice.path}`, {
      type: "basic",
      iconUrl: "icons/128.png",
      title: notice.title,
      message: notice.message,
    });
  }
}

chrome.runtime.onMessage.addListener((message: Request, sender, respond: (r: Reply<unknown>) => void) => {
  if (sender.id !== chrome.runtime.id) return false;
  handle(message).then(
    (value) => respond({ ok: true, value }),
    (e: unknown) =>
      respond({
        ok: false,
        code: e instanceof CompanionError ? e.code : "unexpected",
        message: e instanceof CompanionError ? e.message : "Something went wrong in the extension. Try again.",
      }),
  );
  return true; // answered later
});

chrome.runtime.onInstalled.addListener(({ reason }) => {
  if (reason === "install") void chrome.runtime.openOptionsPage();
});

// Created on every start: Chrome may drop alarms when the browser is restarted.
void chrome.alarms.create(CHECK, { periodInMinutes: CHECK_MINUTES });
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === CHECK) check().catch((e: unknown) => console.warn("ConnectIQ check failed:", e instanceof Error ? e.message : e));
});

chrome.notifications.onClicked.addListener((id) => {
  void (async () => {
    const path = id.slice(id.indexOf("|") + 1);
    await chrome.tabs.create({ url: (await companion.stored()).server + path });
    await chrome.notifications.clear(id);
  })();
});
