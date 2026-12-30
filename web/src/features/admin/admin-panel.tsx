// The administrator looks after the rule documents. They never see customer cases.
"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import type { Session } from "../auth/session";
import { CaseHistory } from "./case-history";

export function AdminPanel({ session }: { session: Session }) {
  const queries = useQueryClient();
  const rebuild = useMutation({
    mutationFn: () => api("/admin/sops/reindex", session.token, { method: "POST" }),
    onSettled: () => queries.invalidateQueries({ queryKey: ["admin-audit"] }),
  });
  return (
    <div className="space-y-4">
      <section className="panel space-y-3">
        <h2 className="text-2xl font-semibold">Rule documents</h2>
        <p className="text-sm text-slate-600">
          After changing an SOP, policy or past case, rebuild the search index so new cases use it.
        </p>
        <button className="button-primary" disabled={rebuild.isPending} onClick={() => rebuild.mutate()}>
          {rebuild.isPending ? "Rebuilding…" : "Rebuild search index"}
        </button>
        {rebuild.isSuccess && <p role="status" className="text-sm text-emerald-700">Search index rebuilt.</p>}
        {rebuild.error && <p role="alert" className="text-sm text-rose-700">{rebuild.error.message}</p>}
      </section>
      <CaseHistory token={session.token} />
    </div>
  );
}
