"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { useAuth } from "@/lib/auth";

const NAV = [
  { href: "/", label: "Fleet" },
  { href: "/alerts", label: "Alerts" },
  { href: "/updates", label: "Updates" },
  { href: "/backups", label: "Backups" },
];

/** Layout for logged-in pages: navigation, current user, redirect to /login when not logged in. */
export default function AppShell({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [loading, user, router]);

  if (loading || !user) return <div className="p-10 text-sm text-slate-400">Loading…</div>;

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-800 bg-slate-900 text-slate-200">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-8 gap-y-2 px-4 py-3 sm:px-6">
          <Link href="/" className="flex items-center gap-2 font-semibold text-white">
            <span className="grid h-8 w-8 place-items-center rounded-lg bg-indigo-500 font-mono text-xs text-white">
              QC
            </span>
            QC Fleet Ops
          </Link>
          <nav className="flex flex-wrap gap-1">
            {NAV.map((link) => {
              const active =
                link.href === "/"
                  ? pathname === "/" || pathname.startsWith("/systems")
                  : pathname.startsWith(link.href);
              return (
                <Link
                  key={link.href}
                  href={link.href}
                  className={`rounded-md px-3 py-1.5 text-sm ${active ? "bg-slate-700 font-medium text-white" : "text-slate-300 hover:bg-slate-800"}`}
                >
                  {link.label}
                </Link>
              );
            })}
            <Link href="/status" className="rounded-md px-3 py-1.5 text-sm text-slate-300 hover:bg-slate-800">
              Status page ↗
            </Link>
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm">
            <div className="text-right leading-tight">
              <p className="font-medium text-white" data-testid="current-user">
                {user.full_name}
              </p>
              <p className="text-xs text-slate-400">{user.role}</p>
            </div>
            <button
              onClick={() => {
                logout();
                router.replace("/login");
              }}
              className="rounded-md border border-slate-600 px-3 py-1.5 text-slate-300 hover:bg-slate-800"
            >
              Log out
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6">{children}</main>
    </div>
  );
}
