// What the AI decided about an email: small tags for the list, and the full panel for one case.
import type { CaseRecord } from "./types";
import { categoryLabel, readable } from "./case-labels";
import { isClosed } from "./case-actions";

const tag = "rounded px-2 py-0.5 text-xs font-medium";
const PRIORITY_COLOURS = {
  HIGH: "bg-rose-50 text-rose-700",
  MEDIUM: "bg-amber-50 text-amber-800",
  LOW: "bg-slate-100 text-slate-600",
};

export function ClassificationTags({ item }: { item: CaseRecord }) {
  const sentBack = item.returned && !item.assigned_to && !isClosed(item); // waiting with the agent again
  if (item.status === "RECEIVED" && item.category === "NON_ACTIONABLE") {
    return <span className="text-sm text-slate-600">Restored, not processed yet</span>;
  }
  return (
    <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
      {sentBack && <span className={`${tag} bg-amber-100 text-amber-900`}>Sent back by the officer</span>}
      <span className="text-sm text-slate-600">
        {categoryLabel(item)}{item.dispute_type && ` · ${readable(item.dispute_type)}`}
      </span>
      {item.priority && <span className={`${tag} ${PRIORITY_COLOURS[item.priority]}`}>{readable(item.priority)} priority</span>}
      {item.processing_failed && <span className={`${tag} bg-rose-600 text-white`}>Processing failed</span>}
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
    <section className="panel" aria-label="Classification">
      <h3 className="heading">What the AI read</h3>
      <p className="mt-2 text-sm leading-6">{found.summary}</p>
      <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-slate-100 pt-4 sm:grid-cols-4">
        {facts.map(([label, value]) => <div key={label}>
          <dt className="text-xs text-slate-500">{label}</dt>
          <dd className="mt-0.5 text-sm font-semibold">{value}</dd>
        </div>)}
      </dl>
      {found.uncertain && <p className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">
        The AI is not sure. Please check the classification before deciding.
      </p>}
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
