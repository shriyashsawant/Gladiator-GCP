import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/features/auth/session.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { saveToken, savedSession } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

const kept = new Map();
globalThis.localStorage = {
  getItem: (key) => kept.get(key) ?? null,
  setItem: (key, value) => kept.set(key, value),
  removeItem: (key) => kept.delete(key),
};
const token = (exp) => `x.${btoa(JSON.stringify({ sub: "agent", role: "customer_support_agent", exp }))}.y`;

test("a saved sign-in comes back, and an expired one is thrown away", () => {
  saveToken(token(Date.now() / 1000 + 60));
  assert.equal(savedSession().userId, "agent");
  saveToken(token(Date.now() / 1000 - 60));
  assert.equal(savedSession(), null);
  assert.equal(kept.size, 0);
});
