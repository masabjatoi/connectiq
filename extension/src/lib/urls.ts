/** Address handling: which server we may talk to, and what kind of page you're on. Nothing is read from the page. */

declare const __SERVER__: string | undefined; // set by build.mjs
export const DEFAULT_SERVER = typeof __SERVER__ === "string" ? __SERVER__ : "http://localhost:8080";
const LOCAL = new Set(["localhost", "127.0.0.1"]);

/** The server's origin, or an explanation of what's wrong with the address. */
export function parseServer(input: string): { origin: string } | { problem: string } {
  let url: URL;
  try {
    url = new URL(input.trim());
  } catch {
    return { problem: "Enter the full address, for example http://localhost:8080." };
  }
  if (url.protocol !== "https:" && !(url.protocol === "http:" && LOCAL.has(url.hostname)))
    return { problem: "Use an https address. Plain http is only for ConnectIQ on this computer." };
  if (isLinkedIn(url)) return { problem: "That's LinkedIn. Enter the address where you open ConnectIQ." };
  return { origin: url.origin };
}

function isLinkedIn(url: URL): boolean {
  return url.hostname === "linkedin.com" || url.hostname.endsWith(".linkedin.com");
}

export type Place = { kind: "profile"; url: string } | { kind: "post"; url: string } | { kind: "other" };

/** What the open tab's address says. Query strings are dropped: they can carry tracking or session details. */
export function placeOf(address: string | undefined): Place {
  let url: URL;
  try {
    url = new URL(address ?? "");
  } catch {
    return { kind: "other" };
  }
  if (url.protocol !== "https:" || !isLinkedIn(url)) return { kind: "other" };
  const profile = /^\/in\/([^/]+)/.exec(url.pathname);
  if (profile) return { kind: "profile", url: `https://www.linkedin.com/in/${profile[1]}` };
  if (/^\/(feed\/update|posts)\/[^/]+/.test(url.pathname)) return { kind: "post", url: `https://www.linkedin.com${url.pathname}` };
  return { kind: "other" };
}
