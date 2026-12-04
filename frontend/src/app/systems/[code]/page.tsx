"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import AppShell from "@/components/AppShell";
import Sparkline from "@/components/Sparkline";
import { Badge, Card, Empty, ErrorMessage, Loading, PageTitle, Stat, StatusBadge } from "@/components/ui";
import { formatDateTime, formatTime, KEY_METRIC, KIND_LABEL, nodeSummary, summaryColor } from "@/lib/format";
import { LIVE, useApi } from "@/lib/hooks";
import type { FleetNode, MetricSample, SystemDetail } from "@/lib/types";

export default function SystemPage() {
  return (
    <AppShell>
      <SystemView />
    </AppShell>
  );
}

function SystemView() {
  const { code } = useParams<{ code: string }>();
  const { data: system, isLoading, error } = useApi<SystemDetail>(`/api/systems/${code}`, { refetchInterval: LIVE });

  if (isLoading) return <Loading />;
  if (error || !system) return <ErrorMessage error={error} />;

  return (
    <>
      <Link href="/" className="text-sm text-indigo-600 hover:underline">
        ← Fleet
      </Link>
      <PageTitle title={`${system.code} · ${system.name}`} subtitle={`${system.model} · ${system.location}`}>
        <StatusBadge status={system.status} />
      </PageTitle>

      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Uptime 24 h" value={`${system.uptime_24h.toFixed(2)} %`} />
        <Stat label="Uptime 7 days" value={`${system.uptime_7d.toFixed(2)} %`} />
        <Stat label="Uptime 30 days" value={`${system.uptime_30d.toFixed(2)} %`} />
        <Stat
          label="MTTR (30 days)"
          value={system.mttr_minutes_30d === null ? "–" : `${system.mttr_minutes_30d} min`}
          hint="mean time from alert to all-clear"
        />
      </div>

      <Card title="Rack A · monitored nodes" className="mb-6">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase text-slate-400">
              <tr>
                <th className="py-2 pr-4">Unit</th>
                <th className="pr-4">Node</th>
                <th className="pr-4">Status</th>
                <th className="pr-4">Latest readings</th>
                <th className="pr-4">Last 15 min</th>
                <th className="pr-4">Version</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {system.nodes.map((node) => (
                <NodeRow key={node.id} node={node} />
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="Incidents (30 days)">
        {system.incidents.length === 0 && <Empty>No incidents in the last 30 days.</Empty>}
        <ul className="divide-y divide-slate-100 text-sm">
          {system.incidents.map((incident) => (
            <li key={incident.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span>{incident.title}</span>
              <span className="text-slate-500">
                {formatDateTime(incident.started_at)} ·{" "}
                {incident.resolved_at ? `${incident.duration_minutes} min` : <Badge word="firing" label="ongoing" />}
              </span>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}

function NodeRow({ node }: { node: FleetNode }) {
  const { data: samples } = useApi<MetricSample[]>(`/api/nodes/${node.id}/metrics?minutes=15`, {
    refetchInterval: LIVE,
  });
  const key = KEY_METRIC[node.kind];
  const values = (samples ?? []).map((s) => s.values[key.metric]).filter((v) => v !== undefined);

  return (
    <tr>
      <td className="py-3 pr-4 font-mono text-slate-400">U{node.rack_unit}</td>
      <td className="pr-4">
        <p className="font-mono font-semibold">{node.hostname}</p>
        <p className="text-xs text-slate-500">
          {KIND_LABEL[node.kind]} · {node.ip_address}
        </p>
        <p className="text-xs text-slate-400">check: {node.health_check}</p>
      </td>
      <td className="pr-4">
        <Badge word={node.status} />
        <p className="mt-1 text-xs text-slate-400">
          {formatTime(node.last_check_at)}
          {node.latency_ms !== null && ` · ${node.latency_ms} ms`}
        </p>
      </td>
      <td className={`pr-4 font-mono text-xs ${summaryColor(node)}`}>{nodeSummary(node)}</td>
      <td className="pr-4">
        <Sparkline values={values} threshold={key.threshold} />
        <p className="text-xs text-slate-400">
          {key.unit} · alert above {key.threshold}
        </p>
      </td>
      <td className="pr-4 font-mono text-xs">{node.version}</td>
    </tr>
  );
}
