import Link from "next/link";
import { KIND_LABEL, nodeSummary, summaryColor } from "@/lib/format";
import type { FleetNode, FleetSystem } from "@/lib/types";
import { DOT, StatusBadge } from "./ui";

const NODE_DOT: Record<FleetNode["status"], string> = { up: DOT.green, down: DOT.red, maintenance: DOT.blue };

/** One quantum computer: status, and its rack A from top (switch, U42) to bottom (PDU). */
export default function SystemCard({ system }: { system: FleetSystem }) {
  return (
    <Link
      href={`/systems/${system.code}`}
      data-testid={`system-${system.code}`}
      className="block rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition hover:border-indigo-300"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="font-mono text-sm font-semibold">{system.code}</p>
          <p className="text-sm text-slate-600">{system.name}</p>
        </div>
        <div className="flex flex-col items-end gap-1">
          <StatusBadge status={system.status} />
          {system.active_alerts > 0 && (
            <span className="text-xs text-slate-500">
              {system.active_alerts} active alert{system.active_alerts > 1 ? "s" : ""}
            </span>
          )}
        </div>
      </div>
      <p className="mt-1 text-xs text-slate-400">
        {system.model} · {system.location}
      </p>

      <ul className="mt-4 divide-y divide-slate-100 rounded-lg border border-slate-200 bg-slate-50 font-mono text-xs">
        {system.nodes.map((node) => (
          <li key={node.id} className="flex items-center gap-3 px-3 py-2" data-testid={`node-${node.hostname}`}>
            <span className="w-7 text-slate-400">U{node.rack_unit}</span>
            <span className={`h-2 w-2 shrink-0 rounded-full ${NODE_DOT[node.status]}`} title={node.status} />
            <span className="w-10 font-semibold text-slate-700" title={`${node.hostname} · ${KIND_LABEL[node.kind]}`}>
              {node.hostname.slice(system.code.length + 1)}
            </span>
            <span className={`min-w-0 flex-1 truncate ${summaryColor(node)}`}>{nodeSummary(node)}</span>
            <span className="shrink-0 text-slate-400">v{node.version}</span>
          </li>
        ))}
      </ul>
    </Link>
  );
}
