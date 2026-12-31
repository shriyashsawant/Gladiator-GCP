// Who did what to this case, the AI included, and why.
"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import type { Session } from "../auth/session";
import { deadlineLabel } from "./inbox-rules";
import { HISTORY_ACTIONS, type HistoryEvent } from "./history-labels";

export function History({ caseId, session, changed }: { caseId: string; session: Session; changed: boolean }) {
  const { data } = useQuery({
    queryKey: ["cases", session.userId, caseId, "history"],
    queryFn: ({ signal }) => api<HistoryEvent[]>(`/cases/${encodeURIComponent(caseId)}/history`, session.token, { signal }),
    enabled: changed, // a new case has no history, so nothing is read
    retry: false,
  });
  if (!data?.length) return null;
  return (
    <section className="panel">
      <h3 className="heading">History</h3>
      <ol className="mt-3 space-y-3 text-sm">
        {data.map((event) => <li key={event.at}>
          <p className="font-medium">{event.actor_id} · {HISTORY_ACTIONS[event.action] ?? event.action}</p>
          <p className="whitespace-pre-wrap text-slate-600">{event.reason}</p>
          {event.action === "reject" && <p className="text-slate-600">Instead: {event.chosen_action}</p>}
          {event.final_text && <p className="mt-1 whitespace-pre-wrap rounded-lg bg-slate-50 p-2">{event.final_text}</p>}
          <p className="text-xs text-slate-500">{deadlineLabel(event.at)}</p>
        </li>)}
      </ol>
    </section>
  );
}
