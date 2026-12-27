// The three tabs and the list of cases.
import type { CaseRecord, InboxTab } from "./types";
import { inboxTabs } from "./types";
import { deadlineLabel, inTab, sortCases } from "./inbox-rules";
import { StatusBadge } from "./status-badge";

type Props = { cases: CaseRecord[]; tab: InboxTab; onTab: (tab: InboxTab) => void; onOpen: (id: string) => void };

export function Inbox({ cases, tab, onTab, onOpen }: Props) {
  const visible = sortCases(cases.filter((item) => inTab(item, tab)));
  return (
    <section aria-label="Case inbox">
      <div className="grid gap-3 sm:grid-cols-3" aria-label="Inbox views">
        {inboxTabs.map((name) => (
          <button key={name} aria-pressed={tab === name} onClick={() => onTab(name)}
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
        {visible.map((item) => (
          <li key={item.case_id}>
            <button onClick={() => onOpen(item.case_id)} className="block w-full px-6 py-4 text-left hover:bg-indigo-50/50">
              <span className="flex items-center justify-between gap-3">
                <span className="truncate font-semibold">{item.subject}</span>
                <StatusBadge status={item.status} />
              </span>
              <span className="mt-1 block truncate text-sm text-slate-600">{item.body.replace(item.subject, "").trim()}</span>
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
    </section>
  );
}
