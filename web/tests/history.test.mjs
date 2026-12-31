import assert from "node:assert/strict";
import { test } from "node:test";
import { load } from "./load.mjs";

const { splitReason } = await load("features/cases/history-labels.ts");

test("the AI's entry shows the decision in words and folds away what it looked up", () => {
  const reason = "Read as DISPUTE / UNAUTHORIZED_PAYMENT, HIGH priority.\nSuggested: route_fraud_queue.\nRules: SOP-FRAUD-02 v1.0 (0.6).";
  assert.deepEqual(splitReason({ action: "processed", reason }), {
    summary: "Read as Dispute / Unauthorized payment, High priority.\nSuggested: route fraud queue.",
    details: "Rules: SOP-FRAUD-02 v1.0 (0.6).",
  });
  assert.deepEqual(splitReason({ action: "approve", reason: "OK_AS_IS" }), { summary: "OK_AS_IS", details: "" });
});
