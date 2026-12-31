// What the AI decided about an email: small tags for the list, and the full panel for one case.
import type { CaseRecord } from "./types";
import { categoryLabel, readable } from "./case-labels";
import { isClosed } from "./case-actions";

const tag = "rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ring-inset";
const CATEGORY_COLOURS = {
  DISPUTE: "bg-rose-50 text-rose-700 ring-rose-200",
  GENERAL_QUERY: "bg-sky-50 text-sky-700 ring-sky-200",
  NON_ACTIONABLE: "bg-slate-100 text-slate-600 ring-slate-200",
};
const PRIORITY_COLOURS = {
  HIGH: "bg-rose-600 text-white ring-rose-600",
  MEDIUM: "bg-amber-50 text-amber-800 ring-amber-200",
  LOW: "bg-slate-50 text-slate-600 ring-slate-200",
};

export function ClassificationTags({ item }: { item: CaseRecord }) {
  const colours = item.category ? CATEGORY_COLOURS[item.category] : "bg-white text-slate-500 ring-slate-300";
  const sentBack = item.returned && !item.assigned_to && !isClosed(item); // waiting with the agent again
  return (
    <span className="flex flex-wrap items-center gap-2">
      {sentBack && <span className={`${tag} bg-amber-500 text-white ring-amber-500`}>Sent back by the officer</span>}
      <span className={`${tag} ${colours}`}>{categoryLabel(item)}</span>
      {item.dispute_type && <span className={`${tag} bg-indigo-50 text-indigo-700 ring-indigo-200`}>{readable(item.dispute_type)}</span>}
      {item.priority && <span className={`${tag} ${PRIORITY_COLOURS[item.priority]}`}>{readable(item.priority)} priority</span>}
      {item.processing_failed && <span className={`${tag} bg-rose-600 text-white ring-rose-600`}>Processing failed</span>}
    </span>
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
  const facts = [
    ["Type of email", categoryLabel(item)],
    ["Dispute type", found.dispute_type ? readable(found.dispute_type) : "Not a dispute"],
    ["Priority", readable(found.priority)],
    ["AI confidence", `${Math.round(found.confidence * 100)}%`],
  ];
  return (
    <section className="panel border-l-4 border-l-rose-400" aria-label="Classification">
      <h3 className="heading">Classification</h3>
      <dl className="mt-3 grid gap-3 sm:grid-cols-4">
        {facts.map(([label, value]) => <div key={label}>
          <dt className="text-xs text-slate-500">{label}</dt>
          <dd className="mt-1 text-base font-semibold">{value}</dd>
        </div>)}
      </dl>
      {found.uncertain && <p className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">
        The AI is not sure. Please check the classification before deciding.
      </p>}
      <p className="mt-3 text-sm leading-6">{found.summary}</p>
      {!!found.entities.length && <ul className="mt-3 flex flex-wrap gap-2" aria-label="Details found">
        {found.entities.map((entity, index) => <li key={index} className="rounded-lg bg-slate-100 px-2.5 py-1 text-xs">
          <span className="text-slate-500">{readable(entity.name)}:</span> {entity.value}
        </li>)}
      </ul>}
      {!!found.missing_facts.length && <p className="mt-3 text-sm text-amber-800">
        Missing: {found.missing_facts.join(", ")}
      </p>}
    </section>
  );
}
