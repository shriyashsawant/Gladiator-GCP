// Turns one TypeScript file, and the files it imports, into a module a test can load.
import { readFile } from "node:fs/promises";
import ts from "typescript";

async function toUrl(file) {
  const source = await readFile(file, "utf8");
  let { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  });
  for (const [quoted, name] of outputText.matchAll(/"(\.\.?\/[^"]+)"/g)) {
    outputText = outputText.replace(quoted, `"${await toUrl(new URL(`${name}.ts`, file))}"`);
  }
  return `data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`;
}

export const load = async (path) => import(await toUrl(new URL(`../src/${path}`, import.meta.url)));
