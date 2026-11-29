// Generates TypeScript types from the one JSON Schema (DSH-1). Run: pnpm generate
import { readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";

import { compile } from "json-schema-to-typescript";

const root = new URL("..", import.meta.url);
const schemaPath = fileURLToPath(new URL("src/storey_dashboard_spec/dashboard.schema.json", root));
const outPath = fileURLToPath(new URL("ts/generated.ts", root));

export async function generate() {
  const schema = JSON.parse(await readFile(schemaPath, "utf8"));
  return compile(schema, "Dashboard", {
    bannerComment: "/* Generated from dashboard.schema.json by scripts/generate.mjs. Do not edit. */",
    additionalProperties: false,
    ignoreMinAndMaxItems: true,
    style: { printWidth: 100 },
  });
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  await writeFile(outPath, await generate());
  console.log(`wrote ${outPath}`);
}
