import type { CaseRecord, CaseStatus } from "./types";

export function demoCases(userId: string): CaseRecord[] {
  const make = (id: string, subject: string, hours: number, status: CaseStatus, reason: string): CaseRecord => ({
    case_id: id, subject, sender: "customer@example.test", status, version: 1,
    body: "Hello, please help me check my order. My payment card ends in **** 4821. Thank you.",
    image_refs: [], files: [], skipped_files: [], assigned_to: userId,
    created_at: new Date().toISOString(), act_by: new Date(Date.now() + hours * 3600000).toISOString(),
    reasons: [reason],
  });
  return [
    make("DEMO-002", "Delivery has not arrived", 24, "READY_FOR_REVIEW", "Delivery dispute"),
    { ...make("DEMO-001", "Charged twice for my order", 2, "READY_FOR_REVIEW", "Double charge"),
      body: "Hello, I see two charges for order ORD-DEMO-001. Please check the attached sample receipt. My card ends in **** 4821.",
      files: ["cases/DEMO-001/sample-receipt.svg"], image_refs: ["cases/DEMO-001/sample-receipt.svg"] },
    make("DEMO-003", "Order number requested", 48, "NEEDS_INFORMATION", "Waiting for order number"),
    make("DEMO-004", "An email marked as no reply needed", 72, "SUPPRESSED", "Classified as non-actionable"),
    make("DEMO-005", "Processing interrupted", 4, "RECEIVED", "Processing failed — retry needed"),
  ];
}

// A synthetic illustration for the labelled demo; never fetched from customer storage.
export const demoImage = `<svg xmlns="http://www.w3.org/2000/svg" width="600" height="220">
<rect width="600" height="220" fill="#eef2ff"/>
<g fill="#1e293b" font-family="sans-serif" font-size="22">
<text x="30" y="55">SYNTHETIC SAMPLE RECEIPT</text>
<text x="30" y="110">Order: ORD-DEMO-001</text>
<text x="30" y="165">For screen demonstration only</text></g></svg>`;
