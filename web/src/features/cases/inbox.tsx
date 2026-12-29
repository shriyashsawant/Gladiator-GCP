// The tabs and the list of cases.
import { useState } from "react";
import type { CaseRecord, InboxTab } from "./types";
import { inboxTabs } from "./types";
import { deadlineLabel, inTab, pageCases, sortCases } from "./inbox-rules";
import { StatusBadge } from "./status-badge";
import { ClassificationTags } from "./classification";

type Props = { cases: CaseRecord[]; officer: boolean; tab: InboxTab; onTab: (tab: InboxTab) => void; onOpen: (id: string) => void };

export function Inbox({ cases, officer, tab, onTab, onOpen }: Props) {
  // Emails needing no reply are never assigned to an officer.
  const tabs = officer ? inboxTabs.filter((name) => name !== "No reply needed") : inboxTabs;
  const [requestedPage, setPage] = useState(1);
  const visible = sortCases(cases.filter((item) => inTab(item, tab)));
  const { page, pages, items } = pageCases(visible, requestedPage);
  return (
    <section aria-label="Case inbox">
      <div className="grid gap-3 sm:grid-flow-col sm:auto-cols-fr" aria-label="Inbox views">
        {tabs.map((name) => (
          <button key={name} aria-pressed={tab === name} onClick={() => { setPage(1); onTab(name); }}
            className={`rounded-2xl border p-4 text-left shadow-sm ${tab === name
              ? "border-indigo-600 bg-indigo-600 text-white"
              : "border-slate-200 bg-white hover:border-indigo-300"}`}>
            <span className="block text-3xl font-semibold">{cases.filter((item) => inTab(item, name)).length}</span>
            <span className="mt-1 block text-sm font-medium opacity-80">{name}</span>
          </button>
        ))}
      </div>
      {!visible.length && <p className="panel mt-4 text-center text-slate-500">No cases in this view.</p>}
      {!!visible.length && <ul className="mt-4 divide-y divide-slate-100 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        {items.map((item) => (
          <li key={item.case_id}>
            <button onClick={() => onOpen(item.case_id)} className="block w-full px-6 py-4 text-left hover:bg-indigo-50/50">
              <span className="flex items-center justify-between gap-3">
                <span className="truncate font-semibold">{item.subject}</span>
                <StatusBadge status={item.status} />
              </span>
              <span className="mt-2 block"><ClassificationTags item={item} /></span>
              <span className="mt-2 block truncate text-sm text-slate-600">{item.body.replace(item.subject, "").trim()}</span>
              <span className="mt-2 flex flex-wrap gap-x-4 text-xs text-slate-500">
                <span>{item.sender}</span>
                <span>Received {deadlineLabel(item.created_at)}</span>
                {item.act_by && <span className="font-semibold text-rose-700">Act by {deadlineLabel(item.act_by)}</span>}
                {!!item.reasons.length && <span>{item.reasons.join(" · ")}</span>}
              </span>
            </button>
          </li>
        ))}
      </ul>}
      {visible.length > 0 && <nav aria-label="Inbox pages" className="mt-4 flex items-center justify-between gap-3">
        <button className="button-secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button>
        <p role="status" className="text-sm text-slate-600">Page {page} of {pages} · {visible.length} cases</p>
        <button className="button-secondary" disabled={page === pages} onClick={() => setPage(page + 1)}>Next</button>
      </nav>}
    </section>
  );
}
