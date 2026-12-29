"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useState, type KeyboardEvent } from "react";
import { api } from "@/lib/api-client";
import { deadlineLabel } from "../cases/inbox-rules";

type HistoryEvent = {
  actor_id: string;
  actor_role: string;
  action: string;
  reason: string;
  at: string;
  recommended_action: string | null;
  recommended_text: string | null;
  chosen_action: string | null;
  final_text: string | null;
};

const HISTORY_ACTIONS: Record<string, string> = {
  approve: "Approved",
  edit: "Edited and approved",
  reject: "Rejected",
  escalate: "Escalated to the dispute officer",
  restore: "Restored",
};

const ACTOR_ROLES: Record<string, string> = {
  customer_support_agent: "Support agent",
  dispute_resolution_officer: "Dispute officer",
  administrator: "Administrator",
};

// Display one decision, with the recorded reply text available on demand.
function HistoryEntry({ event }: { event: HistoryEvent }) {
  const { recommended_text: draft, final_text: final } = event;
  const sameReply = Boolean(draft && draft === final);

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
      {(draft || final) && (
        <details className="rounded-lg border border-slate-200 bg-slate-50 text-sm">
          <summary className="cursor-pointer rounded-lg px-3 py-2.5 font-medium text-slate-800 hover:bg-slate-100">
            Reply text
          </summary>
          <dl className={`grid gap-4 border-t border-slate-200 px-3 py-3 ${draft && final && !sameReply ? "sm:grid-cols-2" : ""}`}>
            {draft && (
              <div className="min-w-0">
                <dt className="font-medium text-slate-900">{sameReply ? "Draft and final reply" : "Draft reply"}</dt>
                <dd className="mt-1 whitespace-pre-wrap text-slate-700 [overflow-wrap:anywhere]">{draft}</dd>
              </div>
            )}
            {final && !sameReply && (
              <div className="min-w-0">
                <dt className="font-medium text-slate-900">Final reply</dt>
                <dd className="mt-1 whitespace-pre-wrap text-slate-700 [overflow-wrap:anywhere]">{final}</dd>
              </div>
            )}
          </dl>
        </details>
      )}
    </li>
  );
}

// Load the review history for the case selected by the administrator.
export function CaseHistory({ token }: { token: string }) {
  const optionsId = useId();
  const [search, setSearch] = useState("");
  const [showOptions, setShowOptions] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const cases = useQuery({
    queryKey: ["admin-case-ids", token],
    queryFn: ({ signal }) => api<string[]>("/admin/cases", token, { signal }),
    retry: false,
  });
  const query = search.trim().toLowerCase();
  const matchingIds = cases.data?.filter((id) => id.toLowerCase().includes(query)) ?? [];
  const caseId = matchingIds.find((id) => id.toLowerCase() === query) ?? "";
  const expanded = showOptions && !caseId && matchingIds.length > 0;
  const activeOption = expanded && matchingIds[activeIndex] ? `${optionsId}-${activeIndex}` : undefined;
  const history = useQuery({
    queryKey: ["admin-history", token, caseId],
    queryFn: ({ signal }) => api<HistoryEvent[]>(
      `/admin/cases/${encodeURIComponent(caseId)}/history`, token, { signal },
    ),
    enabled: Boolean(caseId),
    retry: false,
  });
  const events = history.data ?? [];

  useEffect(() => {
    if (activeOption) document.getElementById(activeOption)?.scrollIntoView({ block: "nearest" });
  }, [activeOption]);

  // Fill the field with the chosen case and close the suggestions.
  function selectCase(id: string) {
    setSearch(id);
    setShowOptions(false);
    setActiveIndex(-1);
  }

  // Navigate suggestions without moving focus out of the search field.
  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape" && showOptions) {
      event.preventDefault();
      setShowOptions(false);
      setActiveIndex(-1);
    } else if ((event.key === "ArrowDown" || event.key === "ArrowUp") && !caseId && matchingIds.length) {
      event.preventDefault();
      setShowOptions(true);
      setActiveIndex((index) => event.key === "ArrowDown"
        ? Math.min(index + 1, matchingIds.length - 1)
        : index < 0 ? matchingIds.length - 1 : Math.max(index - 1, 0));
    } else if (event.key === "Enter" && activeOption) {
      event.preventDefault();
      selectCase(matchingIds[activeIndex]);
    }
  }

  return (
    <section className="panel space-y-4">
      <h2 className="text-2xl font-semibold">Case history</h2>
      <div className="relative max-w-sm">
        <label className="block">
          <span className="text-sm font-medium">Case ID</span>
          <input className="field" type="text" role="combobox" value={search} autoComplete="off"
            aria-autocomplete="list" aria-expanded={expanded}
            aria-controls={expanded ? optionsId : undefined} aria-activedescendant={activeOption}
            placeholder={cases.isPending ? "Loading cases…" : "Search or select a case ID"}
            onFocus={() => setShowOptions(true)}
            onBlur={() => { setShowOptions(false); setActiveIndex(-1); }}
            onChange={(event) => { setSearch(event.target.value); setShowOptions(true); setActiveIndex(-1); }}
            onKeyDown={handleKeyDown} />
        </label>
        {expanded && (
          <ul id={optionsId} role="listbox" aria-label="Matching case IDs"
            className="absolute inset-x-0 top-full z-20 mt-1.5 max-h-56 overflow-y-auto rounded-lg border border-slate-200 bg-white p-1 text-sm text-slate-800 shadow-lg">
            {matchingIds.map((id, index) => (
              <li id={`${optionsId}-${index}`} key={id} role="option" aria-selected={activeIndex === index}
                className="cursor-pointer rounded-md px-3 py-2 hover:bg-slate-50 aria-selected:bg-slate-100"
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => selectCase(id)}>
                {id}
              </li>
            ))}
          </ul>
        )}
      </div>
      {cases.error && <p role="alert">{cases.error.message}</p>}
      {cases.isSuccess && cases.data.length === 0 && <p>No cases yet.</p>}
      {query && Boolean(cases.data?.length) && !matchingIds.length && <p role="status">No matching case IDs.</p>}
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
