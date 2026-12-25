// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const DECLARATION =
  /^export interface (\w+) \{[\s\S]*?^\}$|^export type (\w+) =[\s\S]*?;$/gm;

async function declarations(path: string): Promise<Map<string, string>> {
  const text = await readFile(new URL(path, import.meta.url), "utf8");
  return new Map(
    [...text.replaceAll("\r\n", "\n").matchAll(DECLARATION)].map((found) => [
      found[1] ?? found[2] ?? "",
      found[0],
    ]),
  );
}

test("the public types are those of the contract [FR-027]", async () => {
  const contract = await declarations(
    "../../specs/175-typescript-sdk/contracts/sdk-api.ts",
  );
  const written = new Map([
    ...(await declarations("../src/types.ts")),
    ...(await declarations("../src/errors.ts")),
  ]);
  assert.ok(contract.size > 10);
  assert.deepEqual(written, contract);
});
