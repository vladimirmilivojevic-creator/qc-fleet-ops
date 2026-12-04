// Shapes returned by the FastAPI backend (see backend/app/schemas.py).

export type Role = "admin" | "operator" | "viewer";
export type SystemStatus = "operational" | "degraded" | "maintenance" | "outage";
export type NodeKind = "control_pc" | "fpga_controller" | "switch" | "pdu";

export interface Me {
  id: number;
  email: string;
  full_name: string;
  role: Role;
}

export interface FleetNode {
  id: number;
  hostname: string;
  kind: NodeKind;
  model: string;
  rack: string;
  rack_unit: number;
  ip_address: string;
  version: string;
  status: "up" | "down" | "maintenance";
  last_check_at: string | null;
  latency_ms: number | null;
  last_values: Record<string, number>;
  health_check: string;
}

export interface FleetSystem {
  id: number;
  code: string;
  name: string;
  model: string;
  location: string;
  role: "production" | "lab";
  status: SystemStatus;
  active_alerts: number;
  nodes: FleetNode[];
}

export interface Fleet {
  clock: string;
  tick: number;
  tick_seconds: number;
  outage_running: boolean;
  firing_alerts: number;
  open_incidents: number;
  systems: FleetSystem[];
}

export interface Incident {
  id: number;
  system_code: string;
  title: string;
  started_at: string;
  resolved_at: string | null;
  duration_minutes: number | null;
}

export interface SystemDetail extends FleetSystem {
  uptime_24h: number;
  uptime_7d: number;
  uptime_30d: number;
  mttr_minutes_30d: number | null;
  incidents: Incident[];
}

export interface MetricSample {
  ts: string;
  values: Record<string, number>;
}

export interface FleetEvent {
  id: number;
  ts: string;
  kind: string;
  severity: "info" | "warning" | "critical" | "ok";
  message: string;
  system_code: string | null;
  actor: string | null;
}

export interface Alert {
  id: number;
  state: "ok" | "pending" | "firing";
  flapping: boolean;
  severity: "warning" | "critical";
  rule_name: string;
  metric: string;
  operator: string;
  threshold: number;
  last_value: number | null;
  node_hostname: string;
  system_code: string;
  started_at: string | null;
  updated_at: string | null;
  acknowledged_by: string | null;
}

export interface AlertRule {
  id: number;
  name: string;
  node_kind: NodeKind | null;
  metric: string;
  operator: string;
  threshold: number;
  severity: "warning" | "critical";
  for_checks: number;
  clear_checks: number;
  enabled: boolean;
  description: string;
}

export interface Notification {
  id: number;
  channel: "slack" | "discord";
  event: string;
  severity: string;
  title: string;
  status: "queued" | "sending" | "sent" | "dry_run" | "failed";
  error: string | null;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface Release {
  id: number;
  component: NodeKind;
  version: string;
  notes: string;
  fails_health_check: boolean;
  created_at: string;
  nodes_total: number;
  nodes_on_version: number;
}

export interface RolloutStep {
  id: number;
  wave: number;
  node_hostname: string;
  system_code: string;
  status: "pending" | "updating" | "verifying" | "done" | "rolled_back" | "skipped";
  from_version: string;
  detail: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface Rollout {
  id: number;
  release: Release;
  status: "canary" | "awaiting_approval" | "rolling" | "completed" | "rolled_back" | "aborted";
  current_wave: number;
  message: string;
  started_by: string;
  approved_by: string | null;
  created_at: string;
  finished_at: string | null;
  steps: RolloutStep[];
}

export interface Backup {
  id: number;
  created_at: string;
  status: "ok" | "pruned";
  size_bytes: number;
  sha256: string;
  verified: boolean | null;
  file_count: number;
}

export interface RestoreCheck {
  name: string;
  ok: boolean;
  detail: string;
}

export interface RestoreTest {
  id: number;
  job_name: string;
  backup_id: number;
  started_at: string;
  duration_ms: number;
  passed: boolean;
  checks: RestoreCheck[];
}

export interface BackupJob {
  id: number;
  name: string;
  kind: string;
  description: string;
  interval_hours: number;
  keep_daily: number;
  keep_weekly: number;
  last_run_at: string | null;
  kept: number;
  pruned: number;
  last_backup: Backup | null;
  last_restore_test: RestoreTest | null;
}

export interface StatusSystem {
  code: string;
  name: string;
  model: string;
  status: SystemStatus;
  uptime_24h: number;
  uptime_7d: number;
  uptime_30d: number;
  mttr_minutes_30d: number | null;
  incidents_30d: number;
  days: { date: string; down_minutes: number }[];
}

export interface StatusPage {
  overall: string;
  generated_at: string;
  systems: StatusSystem[];
  incidents: Incident[];
}
