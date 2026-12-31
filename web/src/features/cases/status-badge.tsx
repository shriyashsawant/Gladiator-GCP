// The coloured status label.
import type { CaseStatus } from "./types";

const STATUS: Record<CaseStatus, [label: string, colours: string]> = {
  RECEIVED: ["New", "bg-sky-100 text-sky-800"],
  NEEDS_INFORMATION: ["Needs information", "bg-amber-100 text-amber-900"],
  ESCALATE: ["Escalated", "bg-rose-100 text-rose-800"],
  READY_FOR_REVIEW: ["Ready for review", "bg-violet-100 text-violet-800"],
  SUPPRESSED: ["No reply needed", "bg-slate-200 text-slate-700"],
  APPROVED: ["Approved", "bg-emerald-100 text-emerald-800"],
  REJECTED: ["Rejected", "bg-rose-100 text-rose-800"],
};

export function StatusBadge({ status }: { status: CaseStatus }) {
  const [label, colours] = STATUS[status];
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold ${colours}`}>
      <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" />{label}
    </span>
  );
}
