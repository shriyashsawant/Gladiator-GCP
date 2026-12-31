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

// The AI's entry is long: what it decided is shown, what it looked up is folded away.
const LOOKED_UP = /^(Rules|Policies|Past cases|Model):/;
const CODE = /\b([A-Z_]{3,}|[a-z]+(_[a-z]+)+)\b/g; // HIGH, UNAUTHORIZED_PAYMENT, route_fraud_queue
const words = (code: string) => code.charAt(0) + code.slice(1).toLowerCase().replaceAll("_", " ");

export function splitReason(event: Pick<HistoryEvent, "action" | "reason">) {
  if (event.action !== "processed") return { summary: event.reason, details: "" }; // a person's own words
  const lines = event.reason.split("\n");
  return {
    summary: lines.filter((line) => !LOOKED_UP.test(line)).join("\n").replace(CODE, words),
    details: lines.filter((line) => LOOKED_UP.test(line)).join("\n"),
  };
}
