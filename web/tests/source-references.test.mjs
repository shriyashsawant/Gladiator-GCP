import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";

const source = await readFile(new URL("../src/features/cases/source-references.tsx", import.meta.url), "utf8");

test("reference screen has three labelled source blocks and shows the SOP passage and citation", () => {
  assert.match(source, /Standard operating procedures \(SOPs\)/);
  assert.match(source, /Customer policies/);
  assert.match(source, /Similar past cases/);
  assert.match(source, /\{version && </);
  assert.match(source, /<blockquote[^>]*>\s*\{excerpt \|\| "No passage provided\."\}/);
});

test("past cases are explicitly marked as information only", () => {
  assert.match(source, /For information only\. Past cases do not set policy or decide this case\./);
});

test("missing references get a clear empty state in each block", () => {
  assert.match(source, /No matching SOP was found\./);
  assert.match(source, /No policy passages available\./);
  assert.match(source, /No similar past cases available\./);
});

test("nothing is claimed before a case has been searched", () => {
  assert.match(source, /if \(!result\) return null;/);
});
