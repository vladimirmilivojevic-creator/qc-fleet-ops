"use client";

import { LIVE, useApi } from "@/lib/hooks";
import { formatTime } from "@/lib/format";
import type { FleetEvent } from "@/lib/types";
import { Card, DOT, Empty, Loading } from "./ui";

const SEVERITY_DOT = { critical: DOT.red, warning: DOT.amber, ok: DOT.green, info: DOT.slate };

/** Activity log: alerts, incidents, rollouts, backups and operator actions, newest first. */
export default function ActivityFeed({ limit = 25 }: { limit?: number }) {
  const { data, isLoading } = useApi<FleetEvent[]>(`/api/events?limit=${limit}`, { refetchInterval: LIVE });
  return (
    <Card title="Activity">
      {isLoading && <Loading />}
      {data?.length === 0 && <Empty>No activity yet.</Empty>}
      <ol className="space-y-3" data-testid="activity-feed">
        {data?.map((event) => (
          <li key={event.id} className="flex gap-3 text-sm">
            <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${SEVERITY_DOT[event.severity]}`} />
            <div className="min-w-0">
              <p className="leading-snug">{event.message}</p>
              <p className="text-xs text-slate-400">
                {formatTime(event.ts)} · {event.kind}
                {event.actor && ` · ${event.actor}`}
              </p>
            </div>
          </li>
        ))}
      </ol>
    </Card>
  );
}
