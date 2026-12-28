import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/features/cases/attachment-download.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { downloadAttachment } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

test("attachments use authenticated, uncached requests with encoded names", async (t) => {
  const controller = new AbortController();
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "/api/cases/c1/files/sample%20photo.jpg");
    assert.equal(options.headers.Authorization, "Bearer test-token");
    assert.equal(options.cache, "no-store");
    assert.equal(options.signal, controller.signal);
    return new Response("sample-image", { headers: { "Content-Type": "image/jpeg" } });
  });
  const result = await downloadAttachment("c1", "sample photo.jpg", "test-token", controller.signal);
  assert.equal(await result.text(), "sample-image");
});

test("denied downloads do not return their response bodies as attachments", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response("private diagnostic", { status: 403 }));
  await assert.rejects(downloadAttachment("c1", "photo.jpg", "test-token", new AbortController().signal),
    /Cannot load this file/);
});

test("leaving a case can cancel the file request", async (t) => {
  t.mock.method(globalThis, "fetch", (_, options) => new Promise((resolve, reject) => {
    options.signal.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
  }));
  const controller = new AbortController();
  const download = downloadAttachment("c1", "photo.jpg", "test-token", controller.signal);
  controller.abort();
  await assert.rejects(download, { name: "AbortError" });
});
