"use client";

import Link from "next/link";
import { ErrorMessage, Loading, StatusBadge } from "@/components/ui";
import { formatDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { StatusPage, StatusSystem } from "@/lib/types";

/** Public status page (no login), like the page a data center shows its users. */
export default function PublicStatusPage() {
  const { data, isLoading, error } = useApi<StatusPage>("/api/status", { refetchInterval: 10_000 });

  return (
    <div className="mx-auto max-w-4xl px-4 py-10">
      <header className="mb-8 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 font-semibold">
          <span className="grid h-8 w-8 place-items-center rounded-lg bg-indigo-500 font-mono text-xs text-white">
            QC
          </span>
          QC Fleet Ops · System status
        </div>
        <Link href="/login" className="text-sm text-indigo-600 hover:underline">
          Operator login →
        </Link>
      </header>

      {isLoading && <Loading label="Loading status (the free API may need a moment to wake up)…" />}
      <ErrorMessage error={error} />
      {data && (
        <>
          <div
            data-testid="overall-status"
            className={`mb-8 rounded-xl px-5 py-4 text-lg font-semibold text-white ${
              data.overall === "All systems operational" ? "bg-emerald-600" : "bg-amber-600"
            }`}
          >
            {data.overall}
          </div>

          <div className="space-y-4">
            {data.systems.map((system) => (
              <SystemRow key={system.code} system={system} />
            ))}
          </div>

          <section className="mt-10">
            <h2 className="mb-3 font-semibold">Recent incidents</h2>
            <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white text-sm">
              {data.incidents.map((incident) => (
                <li key={incident.id} className="flex flex-wrap justify-between gap-2 px-4 py-3">
                  <span>
                    <span className="font-mono text-slate-500">{incident.system_code}</span> · {incident.title}
                  </span>
                  <span className="text-slate-500">
                    {formatDateTime(incident.started_at)} ·{" "}
                    {incident.resolved_at ? `resolved in ${incident.duration_minutes} min` : "ongoing"}
                  </span>
                </li>
              ))}
            </ul>
          </section>
          <p className="mt-6 text-xs text-slate-400">
            Simulated fleet. Uptime counts the time without a critical incident; MTTR is the mean time from the alert to
            the all-clear. Updated {formatDateTime(data.generated_at)}.
          </p>
        </>
      )}
    </div>
  );
}

function barColor(minutes: number): string {
  if (minutes === 0) return "bg-emerald-500";
  if (minutes < 30) return "bg-amber-400";
  return "bg-red-500";
}

function SystemRow({ system }: { system: StatusSystem }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm" data-testid={`status-${system.code}`}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="font-semibold">
            {system.name} <span className="font-mono text-sm text-slate-400">{system.code}</span>
          </p>
          <p className="text-xs text-slate-500">{system.model}</p>
        </div>
        <StatusBadge status={system.status} />
      </div>
      <div className="mt-4 flex h-8 gap-[2px]" aria-label="Downtime per day, last 30 days">
        {system.days.map((day) => (
          <div
            key={day.date}
            title={`${day.date}: ${day.down_minutes === 0 ? "no downtime" : `${day.down_minutes} min down`}`}
            className={`flex-1 rounded-sm ${barColor(day.down_minutes)}`}
          />
        ))}
      </div>
      <div className="mt-2 flex flex-wrap justify-between gap-2 text-xs text-slate-500">
        <span>30 days ago</span>
        <span>
          Uptime 30 d <b className="text-slate-800">{system.uptime_30d.toFixed(3)} %</b> · 7 d{" "}
          {system.uptime_7d.toFixed(2)} % · MTTR{" "}
          <b className="text-slate-800">{system.mttr_minutes_30d === null ? "–" : `${system.mttr_minutes_30d} min`}</b>{" "}
          · {system.incidents_30d} incidents
        </span>
        <span>today</span>
      </div>
    </div>
  );
}
