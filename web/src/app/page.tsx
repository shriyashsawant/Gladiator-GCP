"use client";

import { useEffect, useState } from "react";
import { LoginForm } from "@/features/auth/login-form";
import type { Session } from "@/features/auth/session";
import { Desk } from "@/features/cases/desk";
import { queryClient } from "@/lib/query-client";

export default function Home() {
  // Kept in memory: signing out or refreshing removes this session's token.
  const [session, setSession] = useState<Session | null>(null);
  useEffect(() => {
    if (!session) return;
    const timer = setTimeout(() => { queryClient.clear(); setSession(null); }, session.expiresAt - Date.now());
    return () => clearTimeout(timer);
  }, [session]);
  if (!session) return <LoginForm onLogin={setSession} />;

  return (
    <main className="mx-auto max-w-4xl px-4 py-8 sm:px-8">
      <header className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Email Dispute Desk</h1>
        <button className="rounded-lg border border-slate-300 px-4 py-2"
          onClick={() => { queryClient.clear(); setSession(null); }}>Sign out</button>
      </header>
      <p className="mt-2 text-sm text-slate-600">Signed in as {session.userId} · {session.role === "dispute_resolution_officer" ? "Dispute officer" : "Support agent"}</p>
      <Desk session={session} />
    </main>
  );
}
