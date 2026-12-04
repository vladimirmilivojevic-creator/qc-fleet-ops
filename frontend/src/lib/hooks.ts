"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";

/** Live data refreshes every few seconds: each request also moves the simulated fleet forward. */
export const LIVE = 4000;

/** GET an API path with TanStack Query (caching, loading and error state). */
export function useApi<T>(path: string | null, options: { refetchInterval?: number } = {}) {
  return useQuery({
    queryKey: [path],
    queryFn: () => api<T>(path!),
    enabled: path !== null,
    ...options,
  });
}

/** POST/PATCH an API path; on success every query is refreshed, so all panels show the new state. */
export function useAction<TBody = void, TResult = unknown>(method: "POST" | "PATCH" = "POST") {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ path, body }: { path: string; body?: TBody }) =>
      api<TResult>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) }),
    onSuccess: () => queryClient.invalidateQueries(),
  });
}
