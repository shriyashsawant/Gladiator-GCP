"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api-client";
import { HistoryTable } from "../cases/history";
import type { HistoryEvent } from "../cases/history-labels";

// Load the review history of the case the administrator types in.
export function CaseHistory({ token }: { token: string }) {
  const [typed, setTyped] = useState("");
  const [caseId, setCaseId] = useState("");
  const history = useQuery({
    queryKey: ["admin-history", token, caseId],
    queryFn: ({ signal }) => api<HistoryEvent[]>(
      `/admin/cases/${encodeURIComponent(caseId)}/history`, token, { signal },
    ),
    enabled: Boolean(caseId),
    retry: false,
  });
  const events = history.data ?? [];

  return (
    <section className="panel space-y-4">
      <h2 className="text-2xl font-semibold">Case history</h2>
      <form className="flex flex-wrap items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          if (typed.trim() === caseId) history.refetch();
          else setCaseId(typed.trim());
        }}>
        <label className="block max-w-sm grow">
          <span className="text-sm font-medium">Case ID</span>
          <input className="field" value={typed} placeholder="DSP-…" autoComplete="off" required
            onChange={(event) => setTyped(event.target.value)} />
        </label>
        <button className="button-primary" type="submit">Show history</button>
      </form>
      {caseId && history.isPending && <p role="status">Loading case history…</p>}
      {history.error && <p role="alert">{history.error.message}</p>}
      {history.isSuccess && events.length === 0 && <p>No history for this case yet.</p>}
      {events.length > 0 && <HistoryTable events={events} />}
    </section>
  );
}
