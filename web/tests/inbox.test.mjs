import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/features/cases/inbox-rules.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { pageCount, processEach, deadlineLabel } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

test("missing or malformed deadlines display a safe fallback", () => {
  assert.equal(deadlineLabel(null), "Deadline not set");
  assert.equal(deadlineLabel("invalid"), "Deadline not set");
});

test("10 cases fill one page, and an empty tab still shows page one", () => {
  assert.deepEqual([0, 10, 11, 21].map(pageCount), [1, 1, 2, 3]);
});

test("emails are processed one by one, and three failures in a row stop it", async () => {
  const seen = [];
  const run = (bad) => processEach(["a", "b", "c", "d", "e"], async (id) => {
    seen.push(id);
    if (bad.includes(id)) throw new Error("busy");
  }, () => {});
  assert.deepEqual(await run(["b"]), { done: 4, failed: 1, left: 0 });
  assert.deepEqual(seen, ["a", "b", "c", "d", "e"]);
  assert.deepEqual(await run(["a", "b", "c"]), { done: 0, failed: 3, left: 2 });
});

test("a server error is tried once more after a pause, a refused request is not", async () => {
  let calls = 0, waits = 0;
  const run = (status, failures) => {
    calls = 0; waits = 0;
    return processEach(["a"], async () => {
      calls += 1;
      if (calls <= failures) throw Object.assign(new Error("no"), { status });
    }, () => {}, async () => { waits += 1; });
  };
  assert.deepEqual(await run(500, 1), { done: 1, failed: 0, left: 0 });
  assert.deepEqual([calls, waits], [2, 1]);
  assert.deepEqual(await run(500, 2), { done: 0, failed: 1, left: 0 });
  assert.deepEqual(await run(409, 1), { done: 0, failed: 1, left: 0 });
  assert.deepEqual([calls, waits], [1, 0]);
});
