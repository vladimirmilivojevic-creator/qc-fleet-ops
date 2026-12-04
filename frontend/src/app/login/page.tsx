"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import ApiStatus from "@/components/ApiStatus";
import { Button, ErrorMessage } from "@/components/ui";
import { useAuth } from "@/lib/auth";

const DEMO_PASSWORD = "demo1234";

const DEMO_USERS = [
  {
    role: "Operator",
    email: "operator@fleet.demo",
    name: "Markus Steiner",
    can: "Start the simulated outage, roll out updates, run backups and restore tests",
  },
  {
    role: "Admin",
    email: "admin@fleet.demo",
    name: "Lena Huber",
    can: "Everything an operator can, plus alert rules, test notifications and demo reset",
  },
  { role: "Viewer", email: "viewer@fleet.demo", name: "Sophie Wagner", can: "Read-only: dashboards, alerts, history" },
];

export default function LoginPage() {
  const { login } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function signIn(address: string, secret: string) {
    setBusy(true);
    setError(null);
    try {
      await login(address, secret);
      router.replace("/");
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen place-items-center bg-slate-900 px-4 py-10">
      <div className="w-full max-w-lg">
        <div className="mb-6 text-center text-white">
          <span className="mx-auto grid h-12 w-12 place-items-center rounded-xl bg-indigo-500 font-mono text-sm">
            QC
          </span>
          <h1 className="mt-3 text-2xl font-semibold">QC Fleet Ops</h1>
          <p className="mt-1 text-sm text-slate-400">
            Monitoring, staged updates and backups for a simulated data center of trapped-ion quantum computers
          </p>
        </div>

        <div className="rounded-2xl bg-white p-6 shadow-xl">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="font-semibold">Try the demo</h2>
            <ApiStatus />
          </div>
          <div className="space-y-2">
            {DEMO_USERS.map((u) => (
              <button
                key={u.role}
                disabled={busy}
                onClick={() => signIn(u.email, DEMO_PASSWORD)}
                className="w-full rounded-lg border border-slate-200 px-4 py-3 text-left transition hover:border-indigo-400 hover:bg-indigo-50 disabled:opacity-50"
              >
                <span className="font-medium">Log in as {u.role}</span>
                <span className="text-slate-500"> · {u.name}</span>
                <span className="mt-0.5 block text-xs text-slate-500">{u.can}</span>
              </button>
            ))}
          </div>

          <details className="mt-5 text-sm">
            <summary className="cursor-pointer text-slate-500">Log in with email and password</summary>
            <form
              className="mt-3 space-y-3"
              onSubmit={(e) => {
                e.preventDefault();
                signIn(email, password);
              }}
            >
              <input
                className="w-full rounded-md border border-slate-300 px-3 py-2"
                placeholder="Email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
              <input
                className="w-full rounded-md border border-slate-300 px-3 py-2"
                placeholder="Password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <Button type="submit" disabled={busy}>
                Log in
              </Button>
            </form>
          </details>
          <div className="mt-4">
            <ErrorMessage error={error} />
          </div>
        </div>

        <p className="mt-5 text-center text-sm text-slate-400">
          Public view without login:{" "}
          <Link href="/status" className="text-indigo-300 underline">
            status page
          </Link>
        </p>
      </div>
    </div>
  );
}
