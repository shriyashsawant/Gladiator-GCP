// The coloured status label.
import type { CaseStatus } from "./types";

const STATUS: Record<CaseStatus, [label: string, colours: string]> = {
  RECEIVED: ["New", "bg-sky-50 text-sky-700 ring-sky-200"],
  NEEDS_INFORMATION: ["Needs information", "bg-amber-50 text-amber-800 ring-amber-200"],
  ESCALATE: ["Escalated", "bg-rose-50 text-rose-700 ring-rose-200"],
  READY_FOR_REVIEW: ["Ready for review", "bg-indigo-50 text-indigo-700 ring-indigo-200"],
  SUPPRESSED: ["No reply needed", "bg-slate-100 text-slate-600 ring-slate-200"],
  APPROVED: ["Approved", "bg-emerald-50 text-emerald-700 ring-emerald-200"],
  REJECTED: ["Rejected", "bg-rose-50 text-rose-700 ring-rose-200"],
};

export function StatusBadge({ status }: { status: CaseStatus }) {
  const [label, colours] = STATUS[status];
  return <span className={`whitespace-nowrap rounded px-2 py-0.5 text-xs font-semibold ring-1 ring-inset ${colours}`}>{label}</span>;
}
