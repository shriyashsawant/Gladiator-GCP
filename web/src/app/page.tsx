"use client";

import { useEffect, useState } from "react";
import { LoginForm } from "@/features/auth/login-form";
import type { Session } from "@/features/auth/session";
import { Desk } from "@/features/cases/desk";
import { AdminPanel } from "@/features/admin/admin-panel";
import { queryClient } from "@/lib/query-client";

const ROLE_NAMES: Record<Session["role"], string> = {
  customer_support_agent: "Support agent",
  dispute_resolution_officer: "Dispute officer",
  administrator: "Administrator",
};

export default function Home() {
  // Kept in memory: signing out or refreshing removes this session's token.
  const [session, setSession] = useState<Session | null>(null);
  useEffect(() => {
    if (!session) return;
    const timer = setTimeout(() => { queryClient.clear(); setSession(null); }, session.expiresAt - Date.now());
    return () => clearTimeout(timer);
  }, [session]);
  if (!session) return <LoginForm onLogin={setSession} />;

  const role = ROLE_NAMES[session.role];
  return (
    <>
      <header className="bg-slate-900 text-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-3 sm:px-8">
          <h1 className="font-semibold">✉ Email Dispute Desk</h1>
          <div className="flex items-center gap-4 text-sm">
            <span className="text-slate-300">{session.userId} · {role}</span>
            <button className="rounded-lg border border-slate-600 px-3 py-1.5 hover:bg-slate-800"
              onClick={() => { queryClient.clear(); setSession(null); }}>Sign out</button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-4 py-8 sm:px-8">
        {session.role === "administrator" ? <AdminPanel session={session} /> : <Desk session={session} />}
      </main>
    </>
  );
}
