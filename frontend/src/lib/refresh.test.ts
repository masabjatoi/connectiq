import { QueryClient, QueryObserver } from "@tanstack/react-query";
import { expect, test } from "vitest";

import { refresh } from "./refresh";

/** A server whose answers are read when asked and arrive when the test says so, like a slow or hidden tab. */
function slowServer() {
  let saved = "before";
  const arriving: (() => void)[] = [];
  return {
    change: () => (saved = "after"),
    arrive: async () => {
      arriving.shift()?.();
      await new Promise((r) => setTimeout(r, 5));
    },
    waiting: () => arriving.length,
    load: () => {
      const answer = saved;
      return new Promise<string>((done) => arriving.push(() => done(answer)));
    },
  };
}

function watch() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const server = slowServer();
  const observer = new QueryObserver(client, { queryKey: ["work", "today"], queryFn: server.load });
  observer.subscribe(() => {});
  return { client, server, shown: () => observer.getCurrentResult().data };
}

test("a change that arrives during a page's first load is still shown", async () => {
  const { client, server, shown } = watch();
  server.change(); // after the server read the first answer, before that answer arrives
  refresh(client, "work");
  await server.arrive();
  await server.arrive();
  expect(shown()).toBe("after");
});

test("a page that is already loaded loads once more, not twice", async () => {
  const { client, server, shown } = watch();
  await server.arrive();
  server.change();
  refresh(client, "work");
  await server.arrive();
  expect(shown()).toBe("after");
  expect(server.waiting()).toBe(0);
});
