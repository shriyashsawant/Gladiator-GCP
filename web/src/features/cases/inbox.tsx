// The tabs and one page of cases.
import type { CasePage, InboxSort, InboxTab } from "./types";
import { inboxTabs, sortNames, tabKeys } from "./types";
import { deadlineLabel, pageCount } from "./inbox-rules";
import { StatusBadge } from "./status-badge";
import { ClassificationTags } from "./classification";

type Props = {
  data: CasePage; tab: InboxTab; sort: InboxSort; onSort: (sort: InboxSort) => void;
  onTab: (tab: InboxTab) => void; onPage: (page: number) => void;
  onReload: () => void; onOpen: (id: string) => void;
};

export function Inbox({ data, tab, sort, onSort, onTab, onPage, onReload, onOpen }: Props) {
  // The server sends a count only for the tabs this person has.
  const tabs = inboxTabs.filter((name) => tabKeys[name] in data.counts);
  const total = data.counts[tabKeys[tab]] ?? 0;
  const pages = pageCount(total);
  const { page, items } = data;
  return (
    <section aria-label="Case inbox">
      <div className="mb-3 flex flex-wrap items-center justify-end gap-3">
        <label className="flex items-center gap-2 text-sm font-medium">Sort by
          <select className="rounded-lg border border-slate-300 bg-white px-3 py-2" value={sort}
            onChange={(event) => onSort(event.target.value as InboxSort)}>
            {Object.entries(sortNames).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
          </select>
        </label>
        <button className="button-secondary" onClick={onReload}>↻ Reload</button>
      </div>
      <div className="grid gap-3 sm:grid-flow-col sm:auto-cols-fr" aria-label="Inbox views">
        {tabs.map((name) => (
          <button key={name} aria-pressed={tab === name} onClick={() => onTab(name)}
            className={`rounded-2xl border p-4 text-left shadow-sm ${tab === name
              ? "border-indigo-600 bg-indigo-600 text-white"
              : "border-slate-200 bg-white hover:border-indigo-300"}`}>
            <span className="block text-3xl font-semibold">{data.counts[tabKeys[name]]}</span>
            <span className="mt-1 block text-sm font-medium opacity-80">{name}</span>
          </button>
        ))}
      </div>
      {!items.length && <p className="panel mt-4 text-center text-slate-500">No cases in this view.</p>}
      {!!items.length && <ul className="mt-4 divide-y divide-slate-100 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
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
      {total > 0 && <nav aria-label="Inbox pages" className="mt-4 flex items-center justify-between gap-3">
        <button className="button-secondary" disabled={page === 1} onClick={() => onPage(page - 1)}>Previous</button>
        <p role="status" className="text-sm text-slate-600">Page {page} of {pages} · {total} cases</p>
        <button className="button-secondary" disabled={page === pages} onClick={() => onPage(page + 1)}>Next</button>
      </nav>}
    </section>
  );
}
