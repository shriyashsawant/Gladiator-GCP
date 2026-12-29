// The words shown for a case: what kind of email it is, and how far it has got.
import type { CaseRecord } from "./types";

const CATEGORY = { DISPUTE: "Dispute", GENERAL_QUERY: "General query", NON_ACTIONABLE: "No reply needed" };

// "BILLING_MISMATCH" becomes "Billing mismatch".
export const readable = (code: string) => code.charAt(0).toUpperCase() + code.slice(1).toLowerCase().replaceAll("_", " ");

export function categoryLabel(item: CaseRecord): string {
  return item.category ? CATEGORY[item.category] : "Not classified yet";
}

export type Step = { name: string; state: "done" | "now" | "later" | "problem" };

export function progressSteps(item: CaseRecord): Step[] {
  const closed = ["APPROVED", "REJECTED", "SUPPRESSED"].includes(item.status);
  const reviewing = item.status === "READY_FOR_REVIEW" || item.status === "ESCALATE";
  const names = ["Received", "Read and classified", "Review", "Closed"];
  // The step the case is on now. A closed case has finished all of them.
  // A case that needs information may have stopped before it could be classified.
  const stuck = item.status === "NEEDS_INFORMATION";
  const now = closed ? names.length : reviewing || (stuck && item.category) ? 2 : 1;
  const problem = item.processing_failed === true || item.status === "NEEDS_INFORMATION";
  return names.map((name, index) => ({
    name,
    state: index < now ? "done" : index > now ? "later" : problem ? "problem" : "now",
  }));
}
