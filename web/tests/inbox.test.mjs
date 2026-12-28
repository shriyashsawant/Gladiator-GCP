import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/features/cases/inbox-rules.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { sortCases, inTab, pageCases, deadlineLabel } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

test("earliest deadline is first and keeps its reason, without changing the source list", () => {
  const cases = [
    { case_id: "later", act_by: "2026-12-27T12:00:00Z", reasons: ["Delivery dispute"] },
    { case_id: "unknown", act_by: null, reasons: [] },
    { case_id: "urgent", act_by: "2026-12-26T12:00:00Z", reasons: ["Double charge"] },
  ];
  const sorted = sortCases(cases);
  assert.deepEqual(sorted.map((item) => item.case_id), ["urgent", "later", "unknown"]);
  assert.deepEqual(sorted[0].reasons, ["Double charge"]);
  assert.equal(cases[0].case_id, "later");
});

test("tabs separate actionable, waiting and suppressed cases and exclude decided cases", () => {
  assert.equal(inTab({ status: "READY_FOR_REVIEW" }, "Act now"), true);
  assert.equal(inTab({ status: "RECEIVED" }, "Act now"), true);
  assert.equal(inTab({ status: "ESCALATE" }, "Act now"), true);
  assert.equal(inTab({ status: "NEEDS_INFORMATION" }, "Needs information"), true);
  assert.equal(inTab({ status: "SUPPRESSED" }, "No reply needed"), true);
  assert.equal(inTab({ status: "APPROVED" }, "Closed"), true);
  assert.equal(inTab({ status: "REJECTED" }, "Closed"), true);
  for (const status of ["NEEDS_INFORMATION", "SUPPRESSED", "APPROVED", "REJECTED"]) {
    assert.equal(inTab({ status }, "Act now"), false);
  }
});

test("missing or malformed deadlines display a safe fallback", () => {
  assert.equal(deadlineLabel(null), "Deadline not set");
  assert.equal(deadlineLabel("invalid"), "Deadline not set");
});

test("pages contain at most 20 cases without losing or repeating any", () => {
  const cases = Array.from({ length: 41 }, (_, id) => ({ case_id: String(id) }));
  const pages = [1, 2, 3].map((page) => pageCases(cases, page));
  assert.deepEqual(pages.map((page) => page.items.length), [20, 20, 1]);
  assert.deepEqual(pages.flatMap((page) => page.items), cases);
  assert.equal(pages[2].pages, 3);
});

test("removing cases clamps the current page and empty results stay on page one", () => {
  assert.equal(pageCases([{ case_id: "remaining" }], 3).page, 1);
  assert.deepEqual(pageCases([], 2), { page: 1, pages: 1, items: [] });
});
