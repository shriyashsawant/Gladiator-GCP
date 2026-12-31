export type CaseStatus = "RECEIVED" | "NEEDS_INFORMATION" | "ESCALATE" |
  "READY_FOR_REVIEW" | "SUPPRESSED" | "APPROVED" | "REJECTED";

export type SopHit = { sop_id: string; version: string; section: string; excerpt: string; score: number };
export type Reference = { doc_id: string; excerpt: string; score: number };

export type Category = "DISPUTE" | "GENERAL_QUERY" | "NON_ACTIONABLE";
export type Priority = "HIGH" | "MEDIUM" | "LOW";
export type Analysis = {
  category: Category; dispute_type: string | null; priority: Priority; summary: string;
  confidence: number; uncertain: boolean; missing_facts: string[];
  entities: { name: string; value: string }[];
};

// Matches the backend Case response; checkpoint is deliberately not a UI field.
export type CaseRecord = {
  case_id: string;
  category?: Category | null;
  dispute_type?: string | null;
  priority?: Priority | null;
  analysis?: Analysis | null;
  recommendation?: { action_code: string | null; reason: string; approver_role?: string | null; evidence?: string[] } | null;
  draft?: { draft_text: string; written_by?: "template" | "fallback" } | null;
  file_names?: Record<string, string>;
  sender: string;
  subject: string;
  body: string;
  extracted_attachments?: { name: string; text: string; notice?: string }[];
  status: CaseStatus;
  version: number;
  processing_failed?: boolean; // Older case records may not have this field yet.
  sops?: { status: "matched" | "weak" | "no_match"; hits: SopHit[]; policies: Reference[]; history: Reference[] } | null;
  image_refs: string[];
  files: string[];
  skipped_files: string[];
  act_by: string | null;
  reasons: string[];
  assigned_to: string | null;
  returned?: boolean; // the officer sent it back to the agent
  created_at: string;
};

export type Review = {
  decision: "approve" | "edit" | "reject" | "escalate" | "send_back";
  reason: string;
  edited_text?: string;
  chosen_action?: string;
};

export type InboxTab = "Act now" | "Needs information" | "No reply needed" | "With officer" | "Closed";
export const inboxTabs: InboxTab[] = ["Act now", "Needs information", "No reply needed", "With officer", "Closed"];
export const tabKeys = {
  "Act now": "act_now", "Needs information": "needs_information",
  "No reply needed": "no_reply", "With officer": "with_officer", "Closed": "closed",
} as const;
export type CasePage = { items: CaseRecord[]; counts: Partial<Record<(typeof tabKeys)[InboxTab], number>>; page: number; new_ids: string[] };

export type InboxSort = "act_by" | "newest" | "oldest";
export const sortNames: Record<InboxSort, string> = {
  act_by: "Act by (most urgent first)", newest: "Newest first", oldest: "Oldest first",
};
