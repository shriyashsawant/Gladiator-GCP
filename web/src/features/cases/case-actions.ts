// Small rules about what the screen offers.
import type { Session } from "../auth/session";
import type { CaseRecord } from "./types";

export function canOpenUploadedCase(item: CaseRecord, session: Session): boolean {
  return session.role === "customer_support_agent" || item.assigned_to === session.userId;
}

// Decided by a person: nothing may change it.
export function isDecided(item: CaseRecord): boolean {
  return item.status === "APPROVED" || item.status === "REJECTED";
}

// Nothing more to do: decided, or no reply needed.
export function isClosed(item: CaseRecord): boolean {
  return isDecided(item) || item.status === "SUPPRESSED";
}

export function needsRetry(item: CaseRecord): boolean {
  return item.processing_failed === true && !isClosed(item);
}

export function isWaiting(item: CaseRecord): boolean {
  return ["READY_FOR_REVIEW", "NEEDS_INFORMATION", "ESCALATE"].includes(item.status);
}

// The same rules the server enforces: whoever has the case decides it, and each can pass it on.
export function reviewOptions(item: CaseRecord, session: Session) {
  const withOfficer = Boolean(item.assigned_to);
  const officer = session.role === "dispute_resolution_officer";
  const mine = officer ? item.assigned_to === session.userId : !withOfficer;
  // A case nobody could read may be a dispute: the agent passes it on.
  const read = Boolean(item.category ?? item.analysis?.category) || Boolean(item.returned);
  return {
    waitingFor: withOfficer ? "the dispute officer" : "a support agent",
    canDecide: mine && (officer || read),
    canEscalate: !officer && mine,
    canSendBack: officer && mine,
  };
}
