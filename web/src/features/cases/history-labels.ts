// What a history entry holds and the words shown for it, for the case page and the admin.
export type HistoryEvent = {
  actor_id: string;
  actor_role: string;
  action: string;
  reason: string;
  at: string;
  recommended_action: string | null;
  chosen_action: string | null;
  final_text: string | null; // never sent to the administrator
};

export const HISTORY_ACTIONS: Record<string, string> = {
  approve: "Approved",
  edit: "Edited and approved",
  reject: "Rejected",
  escalate: "Escalated to the dispute officer",
  send_back: "Sent back to the support agent",
  restore: "Restored",
  processed: "Processed by the AI",
};
