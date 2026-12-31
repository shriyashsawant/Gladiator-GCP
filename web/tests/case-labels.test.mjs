import assert from "node:assert/strict";
import { test } from "node:test";
import { load } from "./load.mjs";

const { categoryLabel, progressSteps, readable } = await load("features/cases/case-labels.ts");
const states = (item) => progressSteps(item).map((step) => step.state);

test("codes are shown as words", () => {
  assert.equal(readable("BILLING_MISMATCH"), "Billing mismatch");
  assert.equal(categoryLabel({ category: "GENERAL_QUERY" }), "General query");
  assert.equal(categoryLabel({}), "Not classified yet");
});

test("the progress bar follows the case status", () => {
  assert.deepEqual(states({ status: "RECEIVED" }), ["done", "now", "later", "later"]);
  assert.deepEqual(states({ status: "RECEIVED", processing_failed: true }), ["done", "problem", "later", "later"]);
  assert.deepEqual(states({ status: "NEEDS_INFORMATION", category: "DISPUTE" }), ["done", "done", "problem", "later"]);
  assert.deepEqual(states({ status: "NEEDS_INFORMATION" }), ["done", "problem", "later", "later"]);
  assert.deepEqual(states({ status: "ESCALATE" }), ["done", "done", "now", "later"]);
  assert.deepEqual(states({ status: "APPROVED" }), ["done", "done", "done", "done"]);
});
