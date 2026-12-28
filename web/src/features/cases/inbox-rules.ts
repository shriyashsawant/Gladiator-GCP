// Which tab a case belongs in, and the order of the list.
import type { CaseRecord, InboxTab } from "./types";

export function inTab(item: CaseRecord, tab: InboxTab): boolean {
  if (tab === "Needs information") return item.status === "NEEDS_INFORMATION";
  if (tab === "No reply needed") return item.status === "SUPPRESSED";
  if (tab === "Closed") return item.status === "APPROVED" || item.status === "REJECTED";
  return ["RECEIVED", "READY_FOR_REVIEW", "ESCALATE"].includes(item.status);
}

function deadline(item: CaseRecord): number {
  const value = item.act_by ? Date.parse(item.act_by) : NaN;
  return Number.isFinite(value) ? value : Infinity;
}

export function sortCases(cases: CaseRecord[]): CaseRecord[] {
  return [...cases].sort((a, b) => deadline(a) - deadline(b) || a.case_id.localeCompare(b.case_id));
}

export function pageCases(cases: CaseRecord[], requestedPage: number) {
  const pages = Math.max(1, Math.ceil(cases.length / 20));
  const page = Math.max(1, Math.min(requestedPage, pages));
  return { page, pages, items: cases.slice((page - 1) * 20, page * 20) };
}

export function deadlineLabel(value: string | null): string {
  if (!value || !Number.isFinite(Date.parse(value))) return "Deadline not set";
  return new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
