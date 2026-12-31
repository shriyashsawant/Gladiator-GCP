// What the AI decided about an email: small tags for the list, and the full panel for one case.
import type { CaseRecord } from "./types";
import { categoryLabel, readable } from "./case-labels";
import { isClosed } from "./case-actions";

const tag = "whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold";
const PRIORITY_COLOURS = {
  HIGH: "bg-rose-600 text-white",
  MEDIUM: "bg-amber-200 text-amber-900",
  LOW: "bg-slate-100 text-slate-600",
};
const CATEGORY_COLOURS = {
  DISPUTE: "bg-rose-50 text-rose-800",
  GENERAL_QUERY: "bg-sky-50 text-sky-800",
  NON_ACTIONABLE: "bg-slate-100 text-slate-600",
};

// A restored case still holds "no reply needed" until it is processed again.
const restored = (item: CaseRecord) => item.status === "RECEIVED" && item.category === "NON_ACTIONABLE";

export function TypeLabel({ item }: { item: CaseRecord }) {
  if (restored(item)) return <span className="text-slate-500">Restored, not processed yet</span>;
  const colours = item.category ? CATEGORY_COLOURS[item.category] : "text-slate-500";
  return (
    <>
      <span className={`${tag} ${colours}`}>{categoryLabel(item)}</span>
      {item.dispute_type && <span className="mt-1 block pl-2.5 text-xs text-slate-600">{readable(item.dispute_type)}</span>}
    </>
  );
}

export function PriorityBadge({ item }: { item: CaseRecord }) {
  if (!item.priority || restored(item)) return <span className="text-slate-400">None</span>;
  return <span className={`${tag} ${PRIORITY_COLOURS[item.priority]}`}>{readable(item.priority)}</span>;
}

export function SentBack({ item }: { item: CaseRecord }) {
  const waiting = item.returned && !item.assigned_to && !isClosed(item); // with the agent again
  return (
    <>
      {waiting && <span className={`${tag} mt-1 inline-block bg-amber-500 text-white`}>Sent back by the officer</span>}
      {item.processing_failed && <span className={`${tag} mt-1 inline-block bg-rose-600 text-white`}>Processing failed</span>}
    </>
  );
}

export function ClassificationPanel({ item }: { item: CaseRecord }) {
  const found = item.analysis;
  if (!found) {
    return (
      <section className="panel" aria-label="Classification">
        <h3 className="heading">Classification</h3>
        <p className="mt-3 text-sm text-slate-600">Not classified yet.</p>
      </section>
    );
  }
  const rows = [ // type and priority are already at the top of the page
    ["AI confidence", `${Math.round(found.confidence * 100)}%`],
    ...found.entities.map((entity) => [readable(entity.name), entity.value]),
    ...(found.missing_facts.length ? [["Missing", found.missing_facts.join(", ")]] : []),
  ];
  return (
    <section className="table-card" aria-label="Classification">
      <div className="p-5">
        <h3 className="heading">What the AI read</h3>
        <p className="mt-2 rounded-lg bg-indigo-50 px-3 py-2 text-sm leading-6">{found.summary}</p>
        {found.uncertain && <p className="mt-2 rounded-lg bg-amber-100 px-3 py-2 text-sm text-amber-900">
          The AI is not sure. Please check the classification before deciding.
        </p>}
      </div>
      <table className="table">
        <tbody>
          {rows.map(([label, value], index) => <tr key={index}>
            <td className="w-40 text-slate-500">{label}</td>
            <td className="break-words font-semibold">{value}</td>
          </tr>)}
        </tbody>
      </table>
    </section>
  );
}
