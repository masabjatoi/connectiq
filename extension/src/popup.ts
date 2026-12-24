import type { Lookup, State, Summary } from "./lib/types";
import { ask, button, connectView, el, open, pollPairing, showProblem } from "./lib/ui";
import { placeOf } from "./lib/urls";

const main = document.getElementById("main")!;
let stopPolling = () => {};

function render(state: State): void {
  stopPolling();
  showProblem("");
  if (state.kind === "connected") void connected(state.server, state.summary);
  else if (state.kind === "unreachable")
    main.replaceChildren(
      el("p", {}, state.message),
      button("Try again", async () => render(await ask<State>({ type: "state" })), true),
    );
  else {
    main.replaceChildren(connectView(state, render));
    stopPolling = pollPairing(state, render);
  }
}

const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

async function connected(server: string, s: Summary): Promise<void> {
  const due = [s.overdue && `${s.overdue} overdue`, s.due_today && `${s.due_today} due today`].filter(Boolean).join(", ");
  const today = el(
    "section",
    { id: "today" },
    el("p", {}, due || "Nothing due today."),
    s.publishing_attention > 0 &&
      el(
        "p",
        { className: "warn" },
        `${s.publishing_attention} post${s.publishing_attention > 1 ? "s need" : " needs"} a look in Integrations.`,
      ),
    s.next_post &&
      el("p", { className: "quiet" }, `Next post: ${s.next_post.title}, ${new Date(s.next_post.scheduled_for).toLocaleString()}`),
    button("Open ConnectIQ", () => open(server)),
  );
  // activeTab: the address of this tab only, and only because you clicked the button.
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const place = placeOf(tab?.url);
  const here = el("section", { id: "here" });
  main.replaceChildren(here, today);
  if (place.kind === "profile") {
    here.append(el("p", { className: "quiet" }, "Looking in your ConnectIQ…"));
    try {
      here.replaceChildren(...person(server, await ask<Lookup>({ type: "lookup", url: place.url })));
    } catch (e) {
      here.replaceChildren(el("p", { className: "warn" }, (e as Error).message));
    }
  } else if (place.kind === "post") here.append(...post(place.url));
  else here.append(el("p", { className: "quiet" }, "Open a LinkedIn profile or post, then click here to see your notes on it."));
}

function person(server: string, found: Lookup): Node[] {
  if (!found.found)
    return [
      el("h2", {}, "Not in your ConnectIQ"),
      el("p", { className: "quiet" }, "New connections appear after your next LinkedIn import."),
    ];
  const c = found.contact;
  const country = c.country && c.country_state && c.country_state !== "verified" ? `${c.country} (${c.country_state})` : c.country;
  const text = el("textarea", { id: "note", rows: 3, maxLength: 2000, placeholder: "What do you want to remember?" });
  text.setAttribute("aria-label", "Note");
  const done = el("p", { className: "quiet", hidden: true }, "Note saved.");
  return [
    el("h2", {}, c.name),
    el("p", {}, [c.position, c.company].filter(Boolean).join(" at ") || "No position on record"),
    el("p", { className: "quiet" }, [c.city, country].filter(Boolean).join(", ") || "Location unknown"),
    el(
      "p",
      { className: "quiet" },
      c.last_reply_at
        ? `Last replied ${day(c.last_reply_at)}`
        : c.last_message_at
          ? `Last message ${day(c.last_message_at)}, no reply`
          : "No messages on record",
    ),
    found.outreach?.next_follow_up_on
      ? el("p", { className: "warn" }, `You plan to write again on ${day(`${found.outreach.next_follow_up_on}T12:00:00`)}`)
      : el("span"),
    text,
    el(
      "div",
      { className: "row" },
      button(
        "Save note",
        async () => {
          if (!text.value.trim()) return showProblem("Write the note first.");
          await ask({ type: "note", contactId: c.id, text: text.value });
          showProblem("");
          text.value = "";
          done.hidden = false;
        },
        true,
      ),
      button("Open in ConnectIQ", () => open(`${server}/connections/${c.id}`)),
    ),
    done,
  ];
}

function post(url: string): Node[] {
  const notes = el("textarea", { rows: 2, maxLength: 2000, placeholder: "Why are you saving it? (optional)" });
  notes.setAttribute("aria-label", "Notes");
  const done = el("p", { className: "quiet", hidden: true }, "Saved. Find it under Saved in ConnectIQ.");
  const save = button(
    "Save this post",
    async () => {
      await ask({ type: "save", url, notes: notes.value });
      showProblem("");
      save.hidden = notes.hidden = true;
      done.hidden = false;
    },
    true,
  );
  return [
    el("h2", {}, "Save this post"),
    el("p", { className: "quiet" }, "Keeps its link and your note, not its text."),
    notes,
    save,
    done,
  ];
}

document.getElementById("settings")!.addEventListener("click", () => void chrome.runtime.openOptionsPage());
ask<State>({ type: "state" }).then(render, (e: Error) => showProblem(e.message));
