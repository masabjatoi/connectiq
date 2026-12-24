import type { State } from "./lib/types";
import { ask, button, connectView, el, open, pollPairing, showProblem } from "./lib/ui";
import { parseServer } from "./lib/urls";

const main = document.getElementById("main")!;
let stopPolling = () => {};

function line(label: string, value: string, bad = false): HTMLElement {
  return el("div", { className: "line" }, el("span", { className: "quiet" }, label), el("span", { className: bad ? "warn" : "" }, value));
}

function health(state: State): HTMLElement {
  if (state.kind === "connected") {
    const { linkedin, expires_at } = state.summary;
    const li = !linkedin.configured
      ? "Not set up in ConnectIQ"
      : linkedin.status === "connected"
        ? linkedin.can_publish
          ? "Connected, can publish your posts"
          : "Connected, can't publish"
        : linkedin.status
          ? "Needs reconnecting in ConnectIQ"
          : "Not connected in ConnectIQ";
    return el(
      "section",
      { id: "health" },
      el("h2", {}, "Connected"),
      line("ConnectIQ", state.server),
      line("Pair again by", expires_at ? new Date(expires_at).toLocaleDateString() : "No limit"),
      line("LinkedIn", li, linkedin.configured && linkedin.status !== "connected"),
      el(
        "div",
        { className: "row" },
        button("Open ConnectIQ", () => open(state.server), true),
        button("Disconnect this browser", async () => {
          const { told } = await ask<{ told: boolean }>({ type: "disconnect" });
          await load();
          if (!told)
            showProblem("Disconnected here, but ConnectIQ couldn't be told. Also disconnect this browser under Integrations in ConnectIQ.");
        }),
      ),
    );
  }
  if (state.kind === "unreachable")
    return el(
      "section",
      { id: "health" },
      el("h2", {}, "ConnectIQ isn't answering"),
      el("p", {}, state.message),
      el("p", { className: "quiet" }, "You're still paired. This clears by itself once ConnectIQ is running."),
      button("Check again", load, true),
    );
  return connectView(state, render);
}

function server(current: string): HTMLElement {
  const input = el("input", { type: "url", value: current, id: "server" });
  input.setAttribute("aria-label", "ConnectIQ address");
  return el(
    "section",
    {},
    el("h2", {}, "ConnectIQ address"),
    el("p", { className: "quiet" }, "Where you open ConnectIQ. Changing it disconnects this browser from the old one."),
    el(
      "div",
      { className: "row" },
      input,
      button("Save", async () => {
        const parsed = parseServer(input.value);
        if ("problem" in parsed) return showProblem(parsed.problem);
        // Chrome asks you before the extension may talk to an address other than the default. Only that one is asked for.
        const granted = await chrome.permissions.request({ origins: [`${parsed.origin}/*`] });
        if (!granted) return showProblem("Without that permission the extension can't reach ConnectIQ there.");
        render(await ask<State>({ type: "setServer", server: parsed.origin }));
      }),
    ),
  );
}

function notifications(on: boolean): HTMLElement {
  const box = el("input", { type: "checkbox", checked: on, id: "notify" });
  box.addEventListener("change", () => {
    ask({ type: "setNotify", notify: box.checked }).catch((e: Error) => showProblem(e.message));
  });
  return el(
    "section",
    {},
    el("h2", {}, "Notifications"),
    el("label", {}, box, " Tell me when a scheduled post is published, fails, or LinkedIn needs reconnecting"),
  );
}

let settings = { server: "", notify: true };

function render(state: State): void {
  stopPolling();
  showProblem("");
  main.replaceChildren(health(state), notifications(settings.notify), server(state.server));
  stopPolling = pollPairing(state, render);
}

async function load(): Promise<void> {
  settings = await ask({ type: "settings" });
  render(await ask<State>({ type: "state" }));
}

document.getElementById("version")!.textContent = `Version ${chrome.runtime.getManifest().version}`;
load().catch((e: Error) => showProblem(e.message));
