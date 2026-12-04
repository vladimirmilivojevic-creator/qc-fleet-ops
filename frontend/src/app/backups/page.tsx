"use client";

import { useState } from "react";
import AppShell from "@/components/AppShell";
import { Badge, Button, Card, ErrorMessage, Loading, PageTitle } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { formatBytes, formatDateTime, timeAgo } from "@/lib/format";
import { LIVE, useAction, useApi } from "@/lib/hooks";
import type { Backup, BackupJob, RestoreTest } from "@/lib/types";

export default function BackupsPage() {
  const { data: jobs, isLoading } = useApi<BackupJob[]>("/api/backup-jobs", { refetchInterval: LIVE });
  const [selected, setSelected] = useState<number | null>(null);
  const jobId = selected ?? jobs?.[0]?.id ?? null;

  return (
    <AppShell>
      <PageTitle
        title="Backups"
        subtitle="Each backup is a tar.gz archive with a manifest (sha256 of every file). Retention keeps the newest backup of each of the last N days and N weeks. Every day a restore test opens the newest archive and verifies it, because a backup is only proven by a restore."
      />
      {isLoading && <Loading />}
      <div className="mb-6 grid gap-4 lg:grid-cols-3">
        {jobs?.map((job) => (
          <JobCard key={job.id} job={job} selected={job.id === jobId} onSelect={() => setSelected(job.id)} />
        ))}
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        {jobId !== null && <Catalog jobId={jobId} name={jobs?.find((j) => j.id === jobId)?.name ?? ""} />}
        <RestoreTests />
      </div>
    </AppShell>
  );
}

function JobCard({ job, selected, onSelect }: { job: BackupJob; selected: boolean; onSelect: () => void }) {
  const { can } = useAuth();
  const action = useAction();
  const test = job.last_restore_test;

  return (
    <div
      className={`rounded-xl border bg-white p-5 shadow-sm ${selected ? "border-indigo-400 ring-1 ring-indigo-200" : "border-slate-200"}`}
      data-testid={`job-${job.id}`}
    >
      <button onClick={onSelect} className="w-full text-left">
        <p className="font-semibold">{job.name}</p>
        <p className="text-xs text-slate-500">{job.description}</p>
      </button>
      <dl className="mt-3 grid grid-cols-2 gap-y-1 text-xs">
        <dt className="text-slate-400">Schedule</dt>
        <dd>every {job.interval_hours} h</dd>
        <dt className="text-slate-400">Retention</dt>
        <dd>
          keep {job.keep_daily} daily · {job.keep_weekly} weekly
        </dd>
        <dt className="text-slate-400">Catalog</dt>
        <dd>
          {job.kept} kept · {job.pruned} pruned
        </dd>
        <dt className="text-slate-400">Last backup</dt>
        <dd>
          {timeAgo(job.last_backup?.created_at ?? null)}
          {job.last_backup && ` · ${formatBytes(job.last_backup.size_bytes)}`}
        </dd>
        <dt className="text-slate-400">Restore test</dt>
        <dd>{test ? <Badge word={test.passed ? "passed" : "failed"} /> : "–"}</dd>
      </dl>
      {can("admin", "operator") && (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button
            variant="secondary"
            disabled={action.isPending}
            onClick={() => action.mutate({ path: `/api/backup-jobs/${job.id}/run` })}
          >
            Run backup now
          </Button>
          <Button
            variant="secondary"
            testId={`restore-test-${job.id}`}
            disabled={action.isPending}
            onClick={() => action.mutate({ path: `/api/backup-jobs/${job.id}/restore-test` })}
          >
            Run restore test
          </Button>
        </div>
      )}
      <ErrorMessage error={action.error} />
    </div>
  );
}

function Catalog({ jobId, name }: { jobId: number; name: string }) {
  const { data, isLoading } = useApi<Backup[]>(`/api/backup-jobs/${jobId}/backups?limit=40`, {
    refetchInterval: LIVE,
  });
  return (
    <Card title={`Catalog · ${name}`}>
      {isLoading && <Loading />}
      <div className="max-h-[28rem] overflow-y-auto">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-white text-left text-xs uppercase text-slate-400">
            <tr>
              <th className="py-2 pr-3">Created</th>
              <th className="pr-3">Size</th>
              <th className="pr-3">sha256</th>
              <th className="pr-3">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {data?.map((b) => (
              <tr key={b.id} className={b.status === "pruned" ? "text-slate-400" : ""}>
                <td className="py-1.5 pr-3">{formatDateTime(b.created_at)}</td>
                <td className="pr-3 text-xs">
                  {formatBytes(b.size_bytes)} · {b.file_count} files
                </td>
                <td className="pr-3 font-mono text-xs">{b.sha256.slice(0, 10)}…</td>
                <td className="space-x-1 pr-3">
                  <Badge word={b.status} label={b.status === "ok" ? "kept" : "pruned"} />
                  {b.verified === true && <Badge word="passed" label="verified" />}
                  {b.verified === false && <Badge word="failed" label="restore failed" />}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function RestoreTests() {
  const { data, isLoading } = useApi<RestoreTest[]>("/api/restore-tests?limit=15", { refetchInterval: LIVE });
  return (
    <Card title="Restore tests">
      {isLoading && <Loading />}
      <ul className="divide-y divide-slate-100 text-sm" data-testid="restore-tests">
        {data?.map((test) => (
          <li key={test.id} className="py-2">
            <details open={!test.passed}>
              <summary className="flex cursor-pointer flex-wrap items-center gap-2">
                <Badge word={test.passed ? "passed" : "failed"} />
                <span className="flex-1">
                  {test.job_name} · backup #{test.backup_id}
                </span>
                <span className="text-xs text-slate-400">
                  {formatDateTime(test.started_at)} · {test.duration_ms} ms
                </span>
              </summary>
              <ul className="mt-2 space-y-1 pl-2 text-xs">
                {test.checks.map((check) => (
                  <li key={check.name} className={check.ok ? "text-slate-600" : "font-medium text-red-600"}>
                    {check.ok ? "✓" : "✗"} {check.name} <span className="text-slate-400">({check.detail})</span>
                  </li>
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ul>
    </Card>
  );
}
