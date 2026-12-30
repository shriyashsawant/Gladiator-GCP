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

test("whoever has the case decides it, and each role can pass it to the other", async () => {
  const { reviewOptions } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);
  const officer = { userId: "officer", role: "dispute_resolution_officer" };
  const agent = { userId: "agent", role: "customer_support_agent" };
  const options = (item, who) => {
    const { canDecide, canEscalate, canSendBack } = reviewOptions(item, who);
    return [canDecide, canEscalate, canSendBack];
  };
  const theirs = { category: "DISPUTE", assigned_to: "officer" };
  assert.deepEqual(options(theirs, officer), [true, false, true]);
  assert.deepEqual(options(theirs, agent), [false, false, false]);
  const mine = { category: "GENERAL_QUERY", assigned_to: null };
  assert.deepEqual(options(mine, agent), [true, true, false]);
  assert.deepEqual(options(mine, officer), [false, false, false]);
  const unread = { assigned_to: null };
  assert.deepEqual(options(unread, agent), [false, true, false]);
  assert.deepEqual(options({ ...unread, returned: true }, agent), [true, true, false]);
});
