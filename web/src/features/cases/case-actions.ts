// Small rules about what the screen offers.
import type { Session } from "../auth/session";
import type { CaseRecord } from "./types";

export function canOpenUploadedCase(item: CaseRecord, session: Session): boolean {
  return session.role === "customer_support_agent" || item.assigned_to === session.userId;
}

export function needsRetry(item: CaseRecord): boolean {
  return item.processing_failed === true && !["APPROVED", "REJECTED", "SUPPRESSED"].includes(item.status);
}
