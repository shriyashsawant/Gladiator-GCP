// Small rules about what the screen offers.
import type { Session } from "../auth/session";
import type { CaseRecord } from "./types";

export function canOpenUploadedCase(item: CaseRecord, session: Session): boolean {
  return session.role === "customer_support_agent" || item.assigned_to === session.userId;
}

export function needsRetry(item: CaseRecord): boolean {
  return item.processing_failed === true && !["APPROVED", "REJECTED", "SUPPRESSED"].includes(item.status);
}

export function isWaiting(item: CaseRecord): boolean {
  return ["READY_FOR_REVIEW", "NEEDS_INFORMATION", "ESCALATE"].includes(item.status);
}

// The same rules the server enforces: officers decide disputes, agents the rest and can hand one over.
export function reviewOptions(item: CaseRecord, session: Session) {
  // No category could be a dispute, so it is treated as one.
  const category = item.analysis?.category;
  // Some rules need an officer even when the email is not a dispute.
  const disputed = (category !== "GENERAL_QUERY" && category !== "NON_ACTIONABLE")
    || item.recommendation?.approver_role === "dispute_resolution_officer";
  const officer = session.role === "dispute_resolution_officer";
  return {
    waitingFor: disputed ? "the dispute officer" : "a support agent",
    canDecide: officer ? disputed : !disputed,
    canEscalate: !officer && disputed && item.status !== "ESCALATE",
  };
}
