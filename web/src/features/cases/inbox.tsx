import type { CaseRecord, InboxTab } from "./types";
import { inboxTabs } from "./types";
import { deadlineLabel, inTab, sortCases } from "./inbox-rules";

type Props = { cases: CaseRecord[]; tab: InboxTab; onTab: (tab: InboxTab) => void; onOpen: (id: string) => void };

export function Inbox({ cases, tab, onTab, onOpen }: Props) {
  const visible = sortCases(cases.filter((item) => inTab(item, tab)));
  return (
    <section className="mt-8" aria-label="Case inbox">
      <h2 className="text-2xl font-semibold">Inbox</h2>
      <p className="mt-2 text-slate-600">Nearest deadline first. Open a case to inspect its source.</p>
      <div className="my-5 flex flex-wrap gap-2" aria-label="Inbox views">
        {inboxTabs.map((name) => (
          <button key={name} aria-pressed={tab === name} onClick={() => onTab(name)}
            className={tab === name ? "button-primary" : "button-secondary"}>
            {name} ({cases.filter((item) => inTab(item, name)).length})
          </button>
        ))}
      </div>
      {!visible.length && <p className="panel">No cases in this view.</p>}
      <ul className="space-y-3">
        {visible.map((item) => (
          <li key={item.case_id}>
            <button onClick={() => onOpen(item.case_id)} className="panel w-full text-left hover:border-blue-500">
              <span className="text-sm text-slate-500">{item.case_id} · {item.status.replaceAll("_", " ")}</span>
              <span className="mt-1 block text-lg font-semibold text-blue-800">{item.subject}</span>
              <span className="mt-2 block">Act by: {deadlineLabel(item.act_by)}</span>
              <span className="mt-1 block text-sm text-slate-600">Why: {item.reasons.join(" · ") || "Reason not available yet"}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
