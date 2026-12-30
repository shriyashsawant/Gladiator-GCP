"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api-client";
import { deadlineLabel } from "../cases/inbox-rules";

type HistoryEvent = {
  actor_id: string;
  actor_role: string;
  action: string;
  reason: string;
  at: string;
  recommended_action: string | null;
  chosen_action: string | null;
};

const HISTORY_ACTIONS: Record<string, string> = {
  approve: "Approved",
  edit: "Edited and approved",
  reject: "Rejected",
  escalate: "Escalated to the dispute officer",
  send_back: "Sent back to the support agent",
  restore: "Restored",
  processed: "Processed by the AI",
};

const ACTOR_ROLES: Record<string, string> = {
  customer_support_agent: "Support agent",
  dispute_resolution_officer: "Dispute officer",
  administrator: "Administrator",
  system: "Automatic",
};

// Display one decision. Reply text is not sent to the administrator.
function HistoryEntry({ event }: { event: HistoryEvent }) {
  return (
    <li className="space-y-4 rounded-xl border border-slate-200 p-4 sm:p-5">
      <header className="flex flex-wrap items-start justify-between gap-x-5 gap-y-2">
        <div className="min-w-0 [overflow-wrap:anywhere]">
          <h3 className="font-semibold text-slate-900">
            {HISTORY_ACTIONS[event.action] ?? event.action.replaceAll("_", " ")}
          </h3>
          <p className="mt-1 text-sm text-slate-600">
            <span className="font-medium text-slate-800">{event.actor_id}</span>
            {" · "}
            {ACTOR_ROLES[event.actor_role] ?? event.actor_role.replaceAll("_", " ")}
          </p>
        </div>
        <time className="text-sm text-slate-600" dateTime={event.at}>{deadlineLabel(event.at)}</time>
      </header>
      <dl className="grid gap-x-6 gap-y-3 border-t border-slate-100 pt-3 text-sm sm:grid-cols-2">
        <div className="min-w-0 sm:col-span-2">
          <dt className="font-medium text-slate-900">Reason</dt>
          <dd className="mt-1 whitespace-pre-wrap text-slate-700 [overflow-wrap:anywhere]">{event.reason}</dd>
        </div>
        {event.recommended_action && (
          <div className="min-w-0">
            <dt className="font-medium text-slate-900">Recommended action</dt>
            <dd className="mt-1 text-slate-700 [overflow-wrap:anywhere]">{event.recommended_action.replaceAll("_", " ")}</dd>
          </div>
        )}
        {event.chosen_action && (
          <div className="min-w-0">
            <dt className="font-medium text-slate-900">Chosen action</dt>
            <dd className="mt-1 text-slate-700 [overflow-wrap:anywhere]">{event.chosen_action.replaceAll("_", " ")}</dd>
          </div>
        )}
      </dl>
    </li>
  );
}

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
      {events.length > 0 && (
        <ol className="space-y-3" aria-label="Case history entries">
          {events.map((event, index) => <HistoryEntry key={`${caseId}/${event.at}/${index}`} event={event} />)}
        </ol>
      )}
    </section>
  );
}
