import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/features/cases/inbox-rules.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { pageCount, deadlineLabel } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

test("missing or malformed deadlines display a safe fallback", () => {
  assert.equal(deadlineLabel(null), "Deadline not set");
  assert.equal(deadlineLabel("invalid"), "Deadline not set");
});

test("20 cases fill one page, and an empty tab still shows page one", () => {
  assert.deepEqual([0, 20, 21, 41].map(pageCount), [1, 1, 2, 3]);
});
