"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import type { InfiniteData } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api-client";
import { deadlineLabel } from "../cases/inbox-rules";

type Source = { doc_id: string; version?: string | null; section?: string | null; score: number };
type AuditEvent = {
  case_id: string | null; actor_id: string; actor_role: string; event_type: string;
  action: string; reason: string; at: string; status: string | null;
  recommended_action: string | null; chosen_action: string | null;
  sop_matches: Source[]; policy_matches: Source[]; historical_matches: Source[];
  duration_ms: number | null; failure: string | null;
};
type AuditPage = { items: AuditEvent[]; next_cursor: string | null };
type Filters = { caseId: string; eventType: string; status: string; from: string; to: string };
const empty: Filters = { caseId: "", eventType: "", status: "", from: "", to: "" };

function sources(label: string, matches: Source[]) {
  if (!matches.length) return null;
  return <div><dt className="font-medium">{label}</dt><dd>{matches.map((match) => (
    <p key={match.doc_id}>{match.doc_id}{match.version && ` v${match.version}`}
      {match.section && ` · ${match.section}`} · score {match.score.toFixed(3)}</p>
  ))}</dd></div>;
}

function HistoryEntry({ event }: { event: AuditEvent }) {
  return <li className="rounded-xl border border-slate-200 p-4">
    <div className="flex flex-wrap justify-between gap-2">
      <h3 className="font-semibold capitalize">{event.action.replaceAll("_", " ")}</h3>
      <time dateTime={event.at}>{deadlineLabel(event.at)}</time>
    </div>
    <p className="text-sm text-slate-600">{event.case_id && `Case ${event.case_id} · `}
      {event.actor_id} · {event.actor_role.replaceAll("_", " ")} · {event.event_type}</p>
    <p className="mt-2 text-sm">{event.reason}</p>
    <dl className="mt-2 grid gap-2 text-sm sm:grid-cols-2">
      {event.status && <div><dt className="font-medium">Status</dt><dd>{event.status}</dd></div>}
      {event.duration_ms !== null && <div><dt className="font-medium">Duration</dt><dd>{event.duration_ms} ms</dd></div>}
      {event.failure && <div><dt className="font-medium">Failure</dt><dd>{event.failure}</dd></div>}
      {event.recommended_action && <div><dt className="font-medium">Recommended action</dt><dd>{event.recommended_action}</dd></div>}
      {event.chosen_action && <div><dt className="font-medium">Chosen action</dt><dd>{event.chosen_action}</dd></div>}
      {sources("SOPs", event.sop_matches)}
      {sources("Policies", event.policy_matches)}
      {sources("Historical cases", event.historical_matches)}
    </dl>
  </li>;
}

export function CaseHistory({ token }: { token: string }) {
  const [filters, setFilters] = useState(empty);
  const [applied, setApplied] = useState(empty);
  const history = useInfiniteQuery<AuditPage, Error, InfiniteData<AuditPage>,
    (string | Filters)[], string | null>({
    queryKey: ["admin-audit", token, applied],
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
    queryFn: ({ signal, pageParam }) => {
      const params = new URLSearchParams();
      if (applied.caseId) params.set("case_id", applied.caseId);
      if (applied.eventType) params.set("event_type", applied.eventType);
      if (applied.status) params.set("status", applied.status);
      if (applied.from) params.set("date_from", applied.from);
      if (applied.to) params.set("date_to", applied.to);
      if (pageParam) params.set("cursor", pageParam);
      return api<AuditPage>(`/admin/audit-events?${params}`, token, { signal });
    },
    retry: false,
  });
  const events = history.data?.pages.flatMap((page) => page.items) ?? [];
  return <section className="panel space-y-4">
    <h2 className="text-2xl font-semibold">Audit history</h2>
    <form className="grid gap-3 sm:grid-cols-3" onSubmit={(event) => {
      event.preventDefault();
      if (JSON.stringify(filters) === JSON.stringify(applied)) history.refetch();
      else setApplied(filters);
    }}>
      <label>Case ID<input className="field" value={filters.caseId} autoComplete="off"
        onChange={(event) => setFilters({ ...filters, caseId: event.target.value.trim() })} /></label>
      <label>Event type<select className="field" value={filters.eventType}
        onChange={(event) => setFilters({ ...filters, eventType: event.target.value })}>
        <option value="">All</option><option value="human">Human</option><option value="automated">Automated</option>
      </select></label>
      <label>Status<input className="field" value={filters.status} placeholder="matched, failed, APPROVED..."
        onChange={(event) => setFilters({ ...filters, status: event.target.value.trim() })} /></label>
      <label>From<input className="field" type="date" value={filters.from}
        onChange={(event) => setFilters({ ...filters, from: event.target.value })} /></label>
      <label>To<input className="field" type="date" value={filters.to}
        onChange={(event) => setFilters({ ...filters, to: event.target.value })} /></label>
      <button className="button-primary self-end" type="submit">Apply filters</button>
    </form>
    {history.isPending && <p role="status">Loading audit history...</p>}
    {history.isError && <div role="alert" className="space-y-2">
      <p>Could not load audit history: {history.error.message}</p>
      <button className="button-primary" onClick={() => history.refetch()}>Try again</button>
    </div>}
    {history.isSuccess && events.length === 0 && <p>
      {applied.caseId ? `No audit events found for ${applied.caseId}.` : "No matching audit events."}
    </p>}
    {events.length > 0 && <ol className="space-y-3" aria-label="Audit history entries">
      {events.map((event, index) => <HistoryEntry key={`${event.case_id}/${event.at}/${index}`} event={event} />)}
    </ol>}
    {history.hasNextPage && <button className="button-primary" type="button"
      disabled={history.isFetchingNextPage} onClick={() => history.fetchNextPage()}>
      {history.isFetchingNextPage ? "Loading more..." : "Load more events"}
    </button>}
    {history.isSuccess && !history.hasNextPage && events.length > 0 &&
      <p className="text-sm text-slate-600">End of audit history.</p>}
  </section>;
}
