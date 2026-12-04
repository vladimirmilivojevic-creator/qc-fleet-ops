"use client";

import { useQuery } from "@tanstack/react-query";
import { API_URL } from "@/lib/api";
import { Pill } from "./ui";

/** Pings /health so a visitor sees whether the free-tier API is ready (it may need a moment after idling). */
export default function ApiStatus() {
  const { data: online, isFetching } = useQuery({
    queryKey: ["health"],
    queryFn: async () => (await fetch(`${API_URL}/health`)).ok,
    refetchInterval: (query) => (query.state.data ? false : 3000),
    retry: false,
  });
  if (online) return <Pill tone="green">API online</Pill>;
  return (
    <Pill tone="amber" pulse>
      {isFetching ? "Waking up the API…" : "API not reachable yet, retrying…"}
    </Pill>
  );
}
