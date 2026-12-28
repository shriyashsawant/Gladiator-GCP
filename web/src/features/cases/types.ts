export type CaseStatus = "RECEIVED" | "NEEDS_INFORMATION" | "ESCALATE" |
  "READY_FOR_REVIEW" | "SUPPRESSED" | "APPROVED" | "REJECTED";

// Matches the backend Case response; checkpoint is deliberately not a UI field.
export type CaseRecord = {
  case_id: string;
  sender: string;
  subject: string;
  body: string;
  status: CaseStatus;
  version: number;
  processing_failed?: boolean; // Older case records may not have this field yet.
  image_refs: string[];
  files: string[];
  skipped_files: string[];
  act_by: string | null;
  reasons: string[];
  assigned_to: string | null;
  created_at: string;
};

export type InboxTab = "Act now" | "Needs information" | "No reply needed";
export const inboxTabs: InboxTab[] = ["Act now", "Needs information", "No reply needed"];
