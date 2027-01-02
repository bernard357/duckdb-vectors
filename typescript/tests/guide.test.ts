// Source: specs/175-typescript-sdk/spec.md
/** The guide of the documentation says what the SDK does. */
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";

import { POLICY } from "./browser/server.ts";

const root = path.resolve(import.meta.dirname, "../..");
const read = (file: string) => readFile(path.join(root, file), "utf8");
const guide = await read("documentation/typescript-sdk-guide.md");
const reference = await read("documentation/typescript-api-reference.md");

test("the reference explains every code of error, and no other [FR-017, FR-028]", async () => {
  const source = await read("typescript/src/errors.ts");
  const [declared = ""] = /type ErrorCode =[^;]*;/.exec(source) ?? [];
  const codes = [...declared.matchAll(/\| "([^"]+)"/g)].map(([, code]) => code);
  // A table for every program, and one for Node.
  const tables = reference.matchAll(/\| Code \| What to do \|\n([^]*?)\n\n/g);
  const cells = [...tables].map(([, rows]) => rows).join("\n").split("\n").map((row) => row.split("|")[1] ?? "");
  const explained = cells.flatMap((cell) =>
    [...cell.matchAll(/`([^`]+)`/g)].map(([, code]) => code),
  );
  assert.ok(codes.length > 0);
  assert.deepEqual(explained.sort(), codes.sort());
});

test("the guide links to the errors of the reference [FR-028]", () => {
  assert.match(guide, /\(typescript-api-reference#errors\)/);
});

test("the policy of the guide is the one checked in browsers [FR-020, FR-028]", () => {
  const [policy = ""] = /^script-src .*$/m.exec(guide) ?? [];
  assert.equal(`default-src 'none'; ${policy}`, POLICY);
});

test("the guide warns that a visitor can download the whole database [FR-028]", () => {
  const [before = ""] = guide.split("## Step 1");
  assert.match(before, /visitor can download the whole database/);
});
