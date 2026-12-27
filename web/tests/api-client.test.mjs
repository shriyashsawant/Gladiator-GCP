import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/lib/api-client.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { api } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

test("login sends JSON without an authorization header", async (t) => {
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "/api/login");
    assert.equal(options.method, "POST");
    assert.equal(options.headers.get("Content-Type"), "application/json");
    assert.equal(options.headers.has("Authorization"), false);
    return Response.json({ access_token: "test-token" });
  });
  assert.deepEqual(await api("/login", null, { method: "POST", body: "{}" }), {
    access_token: "test-token",
  });
});

test("authenticated requests send the bearer token and preserve API errors", async (t) => {
  t.mock.method(globalThis, "fetch", async (_, options) => {
    assert.equal(options.headers.get("Authorization"), "Bearer test-token");
    return Response.json({ message: "Sign in to continue." }, { status: 401 });
  });
  await assert.rejects(api("/cases", "test-token"), /Sign in to continue/);
});

test("an unavailable API gives a readable error without displaying its response body", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response("Internal diagnostic", { status: 502 }));
  await assert.rejects(api("/login", null), /The API is unavailable/);
});
