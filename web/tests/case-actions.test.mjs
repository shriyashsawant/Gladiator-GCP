import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/features/cases/case-actions.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { needsRetry, canOpenUploadedCase } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

test("Retry comes from the saved case and survives loading a fresh response", () => {
  const reloaded = JSON.parse('{"status":"RECEIVED","processing_failed":true}');
  assert.equal(needsRetry(reloaded), true);
  assert.equal(needsRetry({ status: "RECEIVED" }), false);
  assert.equal(needsRetry({ status: "RECEIVED", processing_failed: false }), false);
  for (const status of ["APPROVED", "REJECTED", "SUPPRESSED"]) {
    assert.equal(needsRetry({ status, processing_failed: true }), false);
  }
});

test("officers only open uploaded cases assigned to them; agents may open new cases", () => {
  const officer = { userId: "officer", role: "dispute_resolution_officer" };
  assert.equal(canOpenUploadedCase({ assigned_to: null }, officer), false);
  assert.equal(canOpenUploadedCase({ assigned_to: "other" }, officer), false);
  assert.equal(canOpenUploadedCase({ assigned_to: "officer" }, officer), true);
  assert.equal(canOpenUploadedCase({ assigned_to: null }, { role: "customer_support_agent" }), true);
});

test("officers decide disputes; agents decide the rest and can only hand a dispute over", async () => {
  const { reviewOptions } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);
  const officer = { userId: "officer", role: "dispute_resolution_officer" };
  const agent = { userId: "agent", role: "customer_support_agent" };
  const dispute = { status: "READY_FOR_REVIEW", analysis: { category: "DISPUTE" } };
  assert.deepEqual(reviewOptions(dispute, officer), { waitingFor: "the dispute officer", canDecide: true, canEscalate: false });
  assert.deepEqual(reviewOptions(dispute, agent), { waitingFor: "the dispute officer", canDecide: false, canEscalate: true });
  assert.equal(reviewOptions({ ...dispute, status: "ESCALATE" }, agent).canEscalate, false);
  const unclassified = { status: "NEEDS_INFORMATION" };
  assert.equal(reviewOptions(unclassified, agent).canDecide, false);
  assert.equal(reviewOptions(unclassified, agent).canEscalate, true);
  assert.equal(reviewOptions(unclassified, officer).canDecide, true);
});
