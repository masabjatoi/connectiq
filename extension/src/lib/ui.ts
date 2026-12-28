import type { Reply, Request, State } from "./types";

export class ReplyError extends Error {}

/** Ask the background worker, which alone holds the token. */
export async function ask<T>(request: Request): Promise<T> {
  const reply = (await chrome.runtime.sendMessage(request)) as Reply<T> | undefined;
  if (!reply) throw new ReplyError("The extension is restarting. Try again.");
  if (!reply.ok) throw new ReplyError(reply.message);
  return reply.value;
}

type Child = Node | string | null | false;

/** Builds elements from text only: nothing from the server is ever treated as HTML. */
export function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  props: Partial<Omit<HTMLElementTagNameMap[K], "style">> = {},
  ...children: Child[]
): HTMLElementTagNameMap[K] {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((c): c is Node | string => c !== null && c !== false));
  return node;
}

export function button(label: string, run: () => Promise<void> | void, primary = false): HTMLButtonElement {
  const b = el("button", { type: "button", className: primary ? "primary" : "" }, label);
  b.addEventListener("click", () => {
    b.disabled = true;
    Promise.resolve(run())
      .catch((e: unknown) => showProblem(e instanceof Error ? e.message : "That didn't work. Try again."))
      .finally(() => {
        b.disabled = false;
      });
  });
  return b;
}

export function showProblem(text: string): void {
  const box = document.getElementById("problem");
  if (!box) return;
  box.textContent = text;
  box.hidden = !text;
}

export const open = (url: string) => chrome.tabs.create({ url }).then(() => undefined);

const ENDED = {
  expired: "The connection expired, as it does after a while. Connect again.",
  revoked: "This browser was disconnected in ConnectIQ. Connect again to use it.",
} as const;

/** The connect steps, the same in the popup and in settings. */
export function connectView(state: State, refresh: (s: State) => void): HTMLElement {
  if (state.kind === "pairing") {
    return el(
      "section",
      {},
      el("h2", {}, "Type this code in ConnectIQ"),
      el("p", { className: "code", id: "code" }, state.userCode),
      el(
        "p",
        { className: "quiet" },
        "Open the approval page, sign in if asked, and type the code. You can open this again there to read it.",
      ),
      el(
        "div",
        { className: "row" },
        button("Open the approval page", () => open(state.approveUrl), true),
        button("Cancel", async () => refresh(await ask<State>({ type: "cancelPairing" }))),
      ),
    );
  }
  const ended = state.kind === "disconnected" ? state.ended : null;
  return el(
    "section",
    {},
    el("h2", {}, "Connect to ConnectIQ"),
    el(
      "p",
      {},
      ended
        ? ENDED[ended]
        : "See your own notes on the person you're viewing, add a note, save a post, and hear when a scheduled post goes out.",
    ),
    el("p", { className: "quiet" }, `Server: ${state.server}`),
    button("Connect", async () => refresh(await ask<State>({ type: "pair" })), true),
  );
}

const POLL_MS = 3_000;
const LOST_MS = 20_000; // longer than the background script waits for ConnectIQ, so only a lost answer gets here

/** While a code is showing, ask every few seconds whether it was approved. An answer that never comes is asked for again. */
export function pollPairing(state: State, refresh: (s: State) => void): () => void {
  if (state.kind !== "pairing") return () => undefined;
  let done = false;
  const settle = (s: State) => {
    if (done) return;
    stop();
    refresh(s);
  };
  let timer = setTimeout(() => {
    timer = setTimeout(() => settle(state), LOST_MS);
    ask<State>({ type: "collect" }).then(settle, () => settle(state));
  }, POLL_MS);
  const stop = () => {
    done = true;
    clearTimeout(timer);
  };
  return stop;
}
