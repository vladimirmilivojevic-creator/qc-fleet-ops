"use client";

import { useState } from "react";
import AppShell from "@/components/AppShell";
import { Badge, Button, Card, Empty, ErrorMessage, Loading, PageTitle, Pill } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { formatTime, KIND_LABEL, timeAgo } from "@/lib/format";
import { LIVE, useAction, useApi } from "@/lib/hooks";
import type { Alert, AlertRule, Notification } from "@/lib/types";

export default function AlertsPage() {
  return (
    <AppShell>
      <PageTitle
        title="Alerts"
        subtitle="An alert fires only after N bad checks in a row and clears after N good ones. If it still fires and clears 4 times within 60 checks, it is marked flapping: one message, then silence until it is stable."
      />
      <div className="grid gap-6">
        <ActiveAlerts />
        <div className="grid gap-6 lg:grid-cols-2">
          <Notifications />
          <Rules />
        </div>
      </div>
    </AppShell>
  );
}

function ActiveAlerts() {
  const { can } = useAuth();
  const { data, isLoading } = useApi<Alert[]>("/api/alerts", { refetchInterval: LIVE });
  const ack = useAction();

  return (
    <Card title="Active alerts">
      {isLoading && <Loading />}
      {data?.length === 0 && <Empty>All quiet. Start the simulated outage on the Fleet page to see alerts here.</Empty>}
      {data && data.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="active-alerts">
            <thead className="text-left text-xs uppercase text-slate-400">
              <tr>
                <th className="py-2 pr-4">State</th>
                <th className="pr-4">Alert</th>
                <th className="pr-4">Node</th>
                <th className="pr-4">Value</th>
                <th className="pr-4">Since</th>
                <th className="pr-4" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.map((alert) => (
                <tr key={alert.id}>
                  <td className="space-x-1 py-2 pr-4">
                    <Badge word={alert.state} />
                    {alert.flapping && <Badge word="flapping" />}
                  </td>
                  <td className="pr-4">
                    <p className="font-medium">{alert.rule_name}</p>
                    <Badge word={alert.severity} />
                  </td>
                  <td className="pr-4 font-mono text-xs">
                    {alert.node_hostname}
                    <p className="text-slate-400">{alert.system_code}</p>
                  </td>
                  <td className="pr-4 font-mono text-xs">
                    {alert.metric} = {alert.last_value ?? "–"}
                    <p className="text-slate-400">
                      rule {alert.operator} {alert.threshold}
                    </p>
                  </td>
                  <td className="pr-4 text-xs text-slate-500">
                    {alert.started_at && alert.state === "firing" ? formatTime(alert.started_at) : "–"}
                  </td>
                  <td className="pr-4 text-right">
                    {alert.acknowledged_by ? (
                      <span className="text-xs text-slate-500">ack: {alert.acknowledged_by}</span>
                    ) : (
                      alert.state === "firing" &&
                      can("admin", "operator") && (
                        <Button
                          variant="secondary"
                          disabled={ack.isPending}
                          onClick={() => ack.mutate({ path: `/api/alerts/${alert.id}/ack` })}
                        >
                          Acknowledge
                        </Button>
                      )
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <ErrorMessage error={ack.error} />
    </Card>
  );
}

const CHANNEL_STYLE = { slack: "bg-[#4A154B] text-white", discord: "bg-[#5865F2] text-white" };

function Notifications() {
  const { can } = useAuth();
  const { data, isLoading } = useApi<Notification[]>("/api/notifications?limit=30", { refetchInterval: LIVE });
  const test = useAction();

  return (
    <Card
      title="Slack / Discord messages"
      action={
        can("admin") && (
          <Button
            variant="secondary"
            disabled={test.isPending}
            onClick={() => test.mutate({ path: "/api/notifications/test" })}
          >
            Send test
          </Button>
        )
      }
    >
      <p className="mb-3 text-xs text-slate-500">
        Every message is built for both channels. Without a webhook URL configured it is stored as <b>dry run</b>: open
        one to see the exact JSON that would be posted.
      </p>
      {isLoading && <Loading />}
      <ul className="divide-y divide-slate-100 text-sm" data-testid="notifications">
        {data?.map((n) => (
          <li key={n.id} className="py-2">
            <details>
              <summary className="flex cursor-pointer flex-wrap items-center gap-2">
                <span
                  className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${CHANNEL_STYLE[n.channel]}`}
                >
                  {n.channel}
                </span>
                <span className="flex-1">{n.title}</span>
                <Badge word={n.status} />
                <span className="text-xs text-slate-400">{timeAgo(n.created_at)}</span>
              </summary>
              <pre className="mt-2 max-h-64 overflow-auto rounded-md bg-slate-900 p-3 text-xs text-slate-100">
                {JSON.stringify(n.payload, null, 2)}
              </pre>
              {n.error && <p className="mt-1 text-xs text-red-600">{n.error}</p>}
            </details>
          </li>
        ))}
      </ul>
      <ErrorMessage error={test.error} />
    </Card>
  );
}

function Rules() {
  const { can } = useAuth();
  const { data, isLoading } = useApi<AlertRule[]>("/api/alert-rules");
  return (
    <Card title="Alert rules">
      {isLoading && <Loading />}
      <ul className="divide-y divide-slate-100 text-sm">
        {data?.map((rule) => (
          <RuleRow key={rule.id} rule={rule} editable={can("admin")} />
        ))}
      </ul>
      {!can("admin") && <p className="mt-3 text-xs text-slate-400">Log in as admin to change thresholds.</p>}
    </Card>
  );
}

function RuleRow({ rule, editable }: { rule: AlertRule; editable: boolean }) {
  const [threshold, setThreshold] = useState(String(rule.threshold));
  const save = useAction<Partial<AlertRule>>("PATCH");
  const path = `/api/alert-rules/${rule.id}`;

  return (
    <li className={`py-3 ${rule.enabled ? "" : "opacity-50"}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{rule.name}</span>
        <Badge word={rule.severity} />
        {!rule.enabled && <Pill tone="slate">disabled</Pill>}
      </div>
      <p className="font-mono text-xs text-slate-500">
        {rule.node_kind ? KIND_LABEL[rule.node_kind] : "every node"}: {rule.metric} {rule.operator} {rule.threshold} ·
        fires after {rule.for_checks} checks, clears after {rule.clear_checks}
      </p>
      {rule.description && <p className="text-xs text-slate-400">{rule.description}</p>}
      {editable && (
        <div className="mt-2 flex items-center gap-2">
          <input
            aria-label={`Threshold for ${rule.name}`}
            className="w-24 rounded-md border border-slate-300 px-2 py-1 font-mono text-xs"
            value={threshold}
            onChange={(e) => setThreshold(e.target.value)}
          />
          <Button
            variant="secondary"
            disabled={save.isPending || threshold === String(rule.threshold) || Number.isNaN(Number(threshold))}
            onClick={() => save.mutate({ path, body: { threshold: Number(threshold) } })}
          >
            Save
          </Button>
          <Button variant="secondary" onClick={() => save.mutate({ path, body: { enabled: !rule.enabled } })}>
            {rule.enabled ? "Disable" : "Enable"}
          </Button>
          <ErrorMessage error={save.error} />
        </div>
      )}
    </li>
  );
}
