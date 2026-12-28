import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

async function importUrl(path, imports = {}) {
  const source = await readFile(new URL(path, import.meta.url), "utf8");
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
    fileName: path,
  });
  const code = outputText.replace(/from "([^"]+)"/g, (statement, name) =>
    imports[name] ? `from "${imports[name]}"` : statement);
  return `data:text/javascript;base64,${Buffer.from(code).toString("base64")}`;
}

const apiUrl = await importUrl("../src/lib/api-client.ts");
// Only submitEmails is tested, so the screen libraries are empty stand-ins.
const stub = (...names) => `data:text/javascript,${names.map((n) => `export const ${n}=0;`).join("")}`;
const { submitEmails } = await import(await importUrl("../src/features/cases/email-intake.tsx", {
  "@/lib/api-client": apiUrl,
  react: stub("useRef", "useState"),
  "@tanstack/react-query": stub("useMutation"),
  "react/jsx-runtime": stub("jsx", "jsxs", "Fragment"),
}));

test("a single .eml uses the authenticated upload route", async (t) => {
  const file = new File(["sample email"], "sample.eml");
  const fetch = t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "/api/cases/eml");
    assert.equal(options.method, "POST");
    assert.equal(options.headers.get("Authorization"), "Bearer test-token");
    assert.equal(options.body.get("file"), file);
    return Response.json({ case_id: "sample" }, { status: 201 });
  });
  assert.deepEqual(await submitEmails([{ file }], "test-token"), [
    { label: "sample.eml", case: { case_id: "sample" } },
  ]);
  assert.equal(fetch.mock.callCount(), 1);
});

test("bulk .eml upload reports each rejection and continues with the other emails", async (t) => {
  const names = ["large.eml", "too-many.eml", "valid.eml"];
  const fetch = t.mock.method(globalThis, "fetch", async (_, { body }) => {
    switch (body.get("file").name) {
      case "large.eml":
        return Response.json({ message: "The file exceeds the 10 MB upload limit." }, { status: 413 });
      case "too-many.eml":
        return Response.json({ message: "The email exceeds the limit of 10 attachments." }, { status: 422 });
      default:
        return Response.json({ case_id: "valid" }, { status: 201 });
    }
  });
  const files = names.map((name) => ({ file: new File(["sample email"], name) }));
  assert.deepEqual(await submitEmails(files, "test-token"), [
    { label: "large.eml", error: "The file exceeds the 10 MB upload limit." },
    { label: "too-many.eml", error: "The email exceeds the limit of 10 attachments." },
    { label: "valid.eml", case: { case_id: "valid" } },
  ]);
  assert.deepEqual(fetch.mock.calls.map(({ arguments: [, options] }) => options.body.get("file").name), names);
});

test("manual submission sends only intake fields and reports each draft's outcome", async (t) => {
  const drafts = [
    { number: 1, sender: "sender@example.com", subject: "", body: "First message" },
    { number: 2, sender: "sender@example.com", subject: "Second", body: "Second message" },
  ];
  const fetch = t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "/api/cases");
    assert.equal(options.method, "POST");
    assert.equal(options.headers.get("Content-Type"), "application/json");
    assert.equal(options.headers.get("Authorization"), "Bearer test-token");
    const payload = JSON.parse(options.body);
    return payload.subject
      ? Response.json({ case_id: "second" }, { status: 201 })
      : Response.json({ message: "Check the fields and try again." }, { status: 422 });
  });
  const accepted = { label: "Manual email 2", case: { case_id: "second" } };
  assert.deepEqual(await submitEmails(drafts, "test-token"), [
    { label: "Manual email 1", error: "Check the fields and try again." },
    accepted,
  ]);
  assert.deepEqual(await submitEmails([drafts[1]], "test-token"), [accepted]);
  assert.deepEqual(fetch.mock.calls.map(({ arguments: [, options] }) => JSON.parse(options.body)), [
    { sender: "sender@example.com", subject: "", body: "First message" },
    { sender: "sender@example.com", subject: "Second", body: "Second message" },
    { sender: "sender@example.com", subject: "Second", body: "Second message" },
  ]);
});
