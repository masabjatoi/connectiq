import type { QueryClient } from "@tanstack/react-query";

/**
 * Loads everything under this key again because it changed on the server.
 *
 * A page still waiting for its first answer needs a second load: that answer may have been read before the change, and
 * invalidating only joins a first load that is already running, which would leave the page out of date for good.
 */
export function refresh(client: QueryClient, key: string): void {
  const filter = { queryKey: [key] };
  const firstLoads = client.getQueryCache().findAll({ ...filter, fetchStatus: "fetching", predicate: (q) => q.state.data === undefined });
  const done = client.invalidateQueries(filter);
  if (firstLoads.length) void done.then(() => client.invalidateQueries({ ...filter, predicate: (q) => firstLoads.includes(q) }));
}
