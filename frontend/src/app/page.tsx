"use client";

import { useRouter } from "next/navigation";
import ActivityFeed from "@/components/ActivityFeed";
import AppShell from "@/components/AppShell";
import SystemCard from "@/components/SystemCard";
import { Button, Card, ErrorMessage, Loading, PageTitle, Pill, Stat } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { formatTime } from "@/lib/format";
import { LIVE, useAction, useApi } from "@/lib/hooks";
import type { Fleet } from "@/lib/types";

export default function FleetPage() {
  return (
    <AppShell>
      <FleetOverview />
    </AppShell>
  );
}

function FleetOverview() {
  const { data: fleet, isLoading, error } = useApi<Fleet>("/api/fleet", { refetchInterval: LIVE });

  if (isLoading) return <Loading />;
  if (error || !fleet) return <ErrorMessage error={error} />;

  const operational = fleet.systems.filter((s) => s.status === "operational").length;
  const nodes = fleet.systems.flatMap((s) => s.nodes);
  return (
    <>
      <PageTitle
        title="Fleet overview"
        subtitle={`Simulated data center with ${fleet.systems.length} trapped-ion systems and ${nodes.length} monitored nodes. Every ${fleet.tick_seconds} s each node gets a health check and a metrics sample.`}
      >
        <Pill tone="slate">simulated clock {formatTime(fleet.clock)}</Pill>
      </PageTitle>

      <OutageControl running={fleet.outage_running} />

      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat
          label="Systems operational"
          value={`${operational} / ${fleet.systems.length}`}
          tone={operational === fleet.systems.length ? "green" : "amber"}
        />
        <Stat label="Nodes up" value={`${nodes.filter((n) => n.status === "up").length} / ${nodes.length}`} />
        <Stat label="Firing alerts" value={fleet.firing_alerts} tone={fleet.firing_alerts ? "red" : "green"} />
        <Stat label="Open incidents" value={fleet.open_incidents} tone={fleet.open_incidents ? "red" : "green"} />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="grid gap-4 md:grid-cols-2 lg:col-span-2">
          {fleet.systems.map((system) => (
            <SystemCard key={system.id} system={system} />
          ))}
        </div>
        <ActivityFeed />
      </div>
    </>
  );
}

function OutageControl({ running }: { running: boolean }) {
  const { can, logout } = useAuth();
  const router = useRouter();
  const start = useAction();
  const reset = useAction();

  return (
    <Card className="mb-6 border-indigo-200 bg-indigo-50/60">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="max-w-3xl text-sm text-slate-700">
          <p className="font-semibold text-slate-900">Simulated outage</p>
          {running ? (
            <p>
              Running. Watch the FPGA controller of <b>qc-inn-02</b> lose its reference clock: the alert fires after 3
              bad checks (~15 s), an incident opens, and it clears by itself after about 2 minutes. The uplink on{" "}
              <b>qc-inn-03</b> flaps and gets muted as flapping.
            </p>
          ) : (
            <p>
              Injects three faults: an FPGA reference clock loss and a cooling problem on qc-inn-02, and a flaky uplink
              on qc-inn-03. Then watch alerts, incidents, Slack/Discord messages and the status page react.
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {can("admin") && (
            <Button
              variant="secondary"
              disabled={reset.isPending}
              onClick={() =>
                // The reset recreates the demo users too, so the current session ends.
                reset.mutate(
                  { path: "/api/simulation/reset" },
                  {
                    onSuccess: () => {
                      logout();
                      router.replace("/login");
                    },
                  },
                )
              }
            >
              {reset.isPending ? "Resetting…" : "Reset demo"}
            </Button>
          )}
          {can("admin", "operator") ? (
            <Button
              testId="start-outage"
              disabled={running || start.isPending}
              onClick={() => start.mutate({ path: "/api/simulation/outage" })}
            >
              {running ? "Outage running…" : "▶ Start simulated outage"}
            </Button>
          ) : (
            <Pill tone="slate">Log in as operator to start it</Pill>
          )}
        </div>
      </div>
      <ErrorMessage error={start.error ?? reset.error} />
    </Card>
  );
}
