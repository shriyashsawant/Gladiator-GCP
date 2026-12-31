// Who did what to this case, the AI included, and why.
"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import { ROLE_NAMES, type Session } from "../auth/session";
import { deadlineLabel } from "./inbox-rules";
import { HISTORY_ACTIONS, type HistoryEvent } from "./history-labels";
import { HistoryReason } from "./history-reason";

export function History({ caseId, session, changed }: { caseId: string; session: Session; changed: boolean }) {
  const { data } = useQuery({
    queryKey: ["cases", session.userId, caseId, "history"],
    queryFn: ({ signal }) => api<HistoryEvent[]>(`/cases/${encodeURIComponent(caseId)}/history`, session.token, { signal }),
    enabled: changed, // a new case has no history, so nothing is read
    retry: false,
  });
  if (changed && !data) return <p className="panel text-sm text-slate-500">Loading history…</p>;
  if (!data?.length) return <p className="panel text-sm text-slate-500">No history for this case yet.</p>;
  return <HistoryTable events={data} />;
}

export function HistoryTable({ events }: { events: HistoryEvent[] }) {
  return (
    <div className="table-card overflow-x-auto">
      <table className="table" aria-label="Case history entries">
        <thead><tr><th>When</th><th>What happened</th><th>Details</th></tr></thead>
        <tbody>
          {events.map((event) => <tr key={event.at}>
            <td className="whitespace-nowrap text-xs text-slate-500">{deadlineLabel(event.at)}</td>
            <td>
              <span className="block font-semibold">{HISTORY_ACTIONS[event.action] ?? event.action}</span>
              <span className="block text-xs text-slate-500">
                {event.actor_id === "system" ? ROLE_NAMES.system : `${event.actor_id} · ${ROLE_NAMES[event.actor_role] ?? event.actor_role}`}
              </span>
            </td>
            <td className="[overflow-wrap:anywhere]">
              <HistoryReason event={event} />
              {event.action === "reject" && <p className="text-slate-600">Instead: {event.chosen_action}</p>}
              {event.final_text && <p className="mt-1 whitespace-pre-wrap rounded-lg bg-slate-50 p-2">{event.final_text}</p>}
            </td>
          </tr>)}
        </tbody>
      </table>
    </div>
  );
}
