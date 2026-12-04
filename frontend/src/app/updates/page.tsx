"use client";

import AppShell from "@/components/AppShell";
import { Badge, Button, Card, Empty, ErrorMessage, Loading, PageTitle, Pill } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { formatDateTime, KIND_LABEL } from "@/lib/format";
import { LIVE, useAction, useApi } from "@/lib/hooks";
import type { Release, Rollout } from "@/lib/types";

const ACTIVE = ["canary", "awaiting_approval", "rolling"];

export default function UpdatesPage() {
  const { data: rollouts, isLoading } = useApi<Rollout[]>("/api/rollouts?limit=10", { refetchInterval: LIVE });
  const active = rollouts?.find((r) => ACTIVE.includes(r.status));

  return (
    <AppShell>
      <PageTitle
        title="Staged updates"
        subtitle="Canary first: the lab system's node is updated and health-checked. A person approves, then one production system is updated per wave. A failed post-update health check rolls the node back automatically and stops the rollout."
      />
      {isLoading && <Loading />}
      <div className="grid gap-6">
        {rollouts && rollouts.length > 0 && <RolloutPanel rollout={active ?? rollouts[0]} />}
        <Releases activeRollout={active !== undefined} />
        <Card title="Rollout history">
          {rollouts?.length === 0 && <Empty>No rollouts yet.</Empty>}
          <ul className="divide-y divide-slate-100 text-sm">
            {rollouts?.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 py-2">
                <Badge word={r.status} />
                <span className="font-mono">
                  {KIND_LABEL[r.release.component]} {r.release.version}
                </span>
                <span className="flex-1 text-slate-500">{r.message}</span>
                <span className="text-xs text-slate-400">
                  {formatDateTime(r.created_at)} · {r.started_by}
                  {r.approved_by && `, approved by ${r.approved_by}`}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </AppShell>
  );
}

function RolloutPanel({ rollout }: { rollout: Rollout }) {
  const { can } = useAuth();
  const action = useAction();
  const waves = Array.from(new Set(rollout.steps.map((s) => s.wave))).sort((a, b) => a - b);
  const running = ACTIVE.includes(rollout.status);

  return (
    <Card
      title={running ? "Running rollout" : "Latest rollout"}
      action={
        can("admin", "operator") &&
        running && (
          <div className="flex gap-2">
            {rollout.status === "awaiting_approval" && (
              <Button
                testId="approve-rollout"
                disabled={action.isPending}
                onClick={() => action.mutate({ path: `/api/rollouts/${rollout.id}/approve` })}
              >
                Approve for production
              </Button>
            )}
            <Button
              variant="danger"
              disabled={action.isPending}
              onClick={() => action.mutate({ path: `/api/rollouts/${rollout.id}/abort` })}
            >
              Abort and roll back
            </Button>
          </div>
        )
      }
    >
      <div className="mb-4 flex flex-wrap items-center gap-3" data-testid="rollout-status">
        <span className="font-mono font-semibold">
          {KIND_LABEL[rollout.release.component]} → {rollout.release.version}
        </span>
        <Badge word={rollout.status} />
        <span className="text-sm text-slate-500">{rollout.message}</span>
      </div>
      <div className="grid gap-3 md:grid-cols-4">
        {waves.map((wave) => (
          <div key={wave} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <p className="mb-2 text-xs font-semibold uppercase text-slate-500">
              {wave === 0 ? "Canary (lab)" : `Wave ${wave}`}
            </p>
            {rollout.steps
              .filter((s) => s.wave === wave)
              .map((step) => (
                <div key={step.id} className="space-y-1" data-testid={`step-${step.node_hostname}`}>
                  <p className="font-mono text-sm font-semibold">{step.node_hostname}</p>
                  <Badge word={step.status} />
                  <p className="text-xs text-slate-500">{step.detail || `on ${step.from_version}`}</p>
                </div>
              ))}
          </div>
        ))}
      </div>
      <ErrorMessage error={action.error} />
    </Card>
  );
}

function Releases({ activeRollout }: { activeRollout: boolean }) {
  const { can } = useAuth();
  const { data, isLoading } = useApi<Release[]>("/api/releases", { refetchInterval: LIVE });
  const start = useAction<{ release_id: number }>();

  return (
    <Card title="Releases">
      {isLoading && <Loading />}
      <ul className="divide-y divide-slate-100 text-sm">
        {data?.map((release) => {
          const everywhere = release.nodes_on_version === release.nodes_total;
          return (
            <li key={release.id} className="flex flex-wrap items-center gap-3 py-3">
              <div className="min-w-64 flex-1">
                <p>
                  <span className="text-slate-500">{KIND_LABEL[release.component]}</span>{" "}
                  <span className="font-mono font-semibold">{release.version}</span>{" "}
                  {release.fails_health_check && <Pill tone="red">fails health check (demo)</Pill>}
                </p>
                <p className="text-xs text-slate-500">{release.notes}</p>
              </div>
              <span className="text-xs text-slate-500">
                on {release.nodes_on_version}/{release.nodes_total} nodes
              </span>
              {can("admin", "operator") && (
                <Button
                  variant="secondary"
                  testId={`roll-out-${release.component}-${release.version}`}
                  disabled={everywhere || activeRollout || start.isPending}
                  onClick={() => start.mutate({ path: "/api/rollouts", body: { release_id: release.id } })}
                >
                  Roll out
                </Button>
              )}
            </li>
          );
        })}
      </ul>
      <ErrorMessage error={start.error} />
    </Card>
  );
}
