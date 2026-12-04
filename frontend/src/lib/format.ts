import type { FleetNode, NodeKind } from "./types";

export function formatTime(iso: string | null): string {
  if (!iso) return "–";
  return new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function formatDateTime(iso: string | null): string {
  if (!iso) return "–";
  return new Date(iso).toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function timeAgo(iso: string | null, now: string | null = null): string {
  if (!iso) return "–";
  const seconds = Math.max(0, ((now ? Date.parse(now) : Date.now()) - Date.parse(iso)) / 1000);
  if (seconds < 60) return `${Math.round(seconds)} s ago`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h ago`;
  return `${Math.round(seconds / 86400)} d ago`;
}

export const KIND_LABEL: Record<NodeKind, string> = {
  control_pc: "Control PC",
  fpga_controller: "FPGA controller",
  switch: "Network switch",
  pdu: "PDU",
};

/** The metric shown in the sparkline for each node kind, with its alert threshold. */
export const KEY_METRIC: Record<NodeKind, { metric: string; unit: string; threshold?: number }> = {
  control_pc: { metric: "cpu_pct", unit: "% CPU", threshold: 95 },
  fpga_controller: { metric: "board_temp_c", unit: "°C board", threshold: 70 },
  switch: { metric: "port_errors", unit: "port errors", threshold: 50 },
  pdu: { metric: "inlet_temp_c", unit: "°C inlet", threshold: 23.5 },
};

/** One-line summary of the latest readings of a node. */
export function nodeSummary(node: FleetNode): string {
  const v = node.last_values;
  if (node.status === "down") return "no response";
  if (node.status === "maintenance") return "updating…";
  switch (node.kind) {
    case "control_pc":
      return `CPU ${v.cpu_pct?.toFixed(0)}% · disk ${v.disk_pct?.toFixed(0)}%`;
    case "fpga_controller":
      return `${v.clock_locked === 0 ? "CLOCK UNLOCKED" : "clock locked"} · ${v.board_temp_c?.toFixed(1)} °C`;
    case "switch":
      return `${v.port_errors?.toFixed(0)} errors · ${v.uplink_mbps?.toFixed(0)} Mbit/s`;
    case "pdu":
      return `${v.inlet_temp_c?.toFixed(1)} °C · ${((v.power_w ?? 0) / 1000).toFixed(2)} kW · ${v.humidity_pct?.toFixed(0)}% RH`;
  }
}

/** Text colour for the readings summary: red when something is wrong. */
export function summaryColor(node: FleetNode): string {
  if (node.status === "down" || node.last_values.clock_locked === 0) return "font-semibold text-red-600";
  if (node.status === "maintenance") return "text-sky-600";
  return "text-slate-600";
}

export function formatBytes(bytes: number): string {
  return bytes < 1024 ? `${bytes} B` : `${(bytes / 1024).toFixed(1)} KB`;
}
