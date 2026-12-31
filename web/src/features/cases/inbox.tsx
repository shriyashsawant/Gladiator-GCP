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

// Leaves out a first line that only repeats the subject, which is already shown above.
const preview = ({ body, subject }: CasePage["items"][number]) =>
  body.startsWith(`${subject}\n`) ? body.slice(subject.length).trimStart() : body;

export function Inbox({ data, tab, sort, onSort, onTab, onPage, onReload, onOpen }: Props) {
  // The server sends a count only for the tabs this person has.
  const tabs = inboxTabs.filter((name) => tabKeys[name] in data.counts);
  const total = data.counts[tabKeys[tab]] ?? 0;
  const pages = pageCount(total);
  const { page, items } = data;
  return (
    <section aria-label="Case inbox">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-slate-300">
        <div className="flex flex-wrap" aria-label="Inbox views">
          {tabs.map((name) => (
            <button key={name} aria-pressed={tab === name} onClick={() => onTab(name)}
              className={`-mb-px border-b-2 px-3 py-2.5 text-sm font-medium ${tab === name
                ? "border-indigo-600 text-indigo-700"
                : "border-transparent text-slate-600 hover:text-slate-900"}`}>
              {name}
              <span className={`ml-2 rounded px-1.5 py-0.5 text-xs tabular-nums ${tab === name
                ? "bg-indigo-600 text-white" : "bg-slate-200 text-slate-700"}`}>{data.counts[tabKeys[name]]}</span>
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2 pb-2">
          <label className="flex items-center gap-2 text-sm text-slate-600">Sort by
            <select className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900" value={sort}
              onChange={(event) => onSort(event.target.value as InboxSort)}>
              {Object.entries(sortNames).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
            </select>
          </label>
          <button className="button-secondary" onClick={onReload}>Reload</button>
        </div>
      </div>
      {!items.length && <p className="panel mt-4 text-center text-sm text-slate-500">No cases in this view.</p>}
      {!!items.length && <ul className="mt-4 divide-y divide-slate-200 overflow-hidden rounded-lg border border-slate-200 bg-white">
        {items.map((item) => (
          <li key={item.case_id}>
            <button onClick={() => onOpen(item.case_id)}
              className="grid w-full gap-x-6 gap-y-1 px-4 py-3 text-left hover:bg-indigo-50 sm:grid-cols-[minmax(0,1fr)_auto]">
              <span className="truncate text-sm font-semibold">{item.subject}</span>
              <span className="sm:justify-self-end"><StatusBadge status={item.status} /></span>
              <span className="truncate text-sm text-slate-600">{preview(item)}</span>
              <span className="text-xs font-semibold text-rose-700 sm:justify-self-end">
                {item.act_by && `Act by ${deadlineLabel(item.act_by)}`}
              </span>
              <span className="sm:col-span-2"><ClassificationTags item={item} /></span>
              <span className="flex flex-wrap gap-x-4 text-xs text-slate-500 sm:col-span-2">
                <span>{item.sender}</span>
                <span>Received {deadlineLabel(item.created_at)}</span>
                {!!item.reasons.length && <span>{item.reasons.join(" · ")}</span>}
              </span>
            </button>
          </li>
        ))}
      </ul>}
      {total > 0 && <nav aria-label="Inbox pages" className="mt-4 flex items-center justify-between gap-3">
        <button className="button-secondary" disabled={page === 1} onClick={() => onPage(page - 1)}>Previous</button>
        <p role="status" className="text-sm text-slate-600">Page {page} of {pages} · {total} {total === 1 ? "case" : "cases"}</p>
        <button className="button-secondary" disabled={page === pages} onClick={() => onPage(page + 1)}>Next</button>
      </nav>}
    </section>
  );
}
