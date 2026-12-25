import { type QueryClient, useQuery } from "@tanstack/react-query";

import { ApiError, api } from "../../api/client";

/** Who is signed in, or null. */
export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await api.me();
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
  });
}

/** Back to the sign-in page, with nothing of the account left in this tab. */
export function forgetAccount(queryClient: QueryClient) {
  queryClient.getMutationCache().clear(); // it remembers what was typed into forms
  // "me" stays and is set, not removed: the page watches it, and wouldn't hear about a new one.
  queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
  queryClient.setQueryData(["me"], null);
}

/** What the sign-in page can offer here: whether accounts can be created and whether email works. */
export function useAuthOptions() {
  return useQuery({ queryKey: ["auth-options"], queryFn: api.authOptions, staleTime: Infinity });
}
