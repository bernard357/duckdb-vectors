// Source: specs/191-exact-matches/spec.md
import assert from "node:assert/strict";
import test from "node:test";

import { Engine } from "../src/engine.ts";
import { compileFilter } from "../src/filters.ts";
import { KnowledgeBase } from "../src/knowledge-base.ts";
import { nodeDuckDB } from "../src/node-duckdb.ts";
import type { Filter } from "../src/types.ts";
import { conformanceSet } from "./conformance-set.ts";
import { type Expected, recorded } from "./replay.ts";

const compile = (filter: unknown) =>
  compileFilter(filter as Filter, { paths: new Set(["$.text"]) });

test("the field text hides the attribute with its name [FR-001]", () => {
  assert.ok(!compile({ text: { contains: "x" } }).text.includes("chunk_attributes"));
  assert.ok(compile({ "$.text": { contains: "x" } }).text.includes("chunk_attributes"));
});

test("the conditions on the fields share one scan, the expression last [FR-006]", () => {
  const { text, params } = compile({
    text: { matches: "a.b", contains: "ab" },
    locator: { prefix: "file" },
  });
  assert.equal(text.split("SELECT").length - 1, 1);
  assert.ok(text.indexOf("contains(") < text.indexOf("regexp_matches("));
  assert.deepEqual(params, ["ab", "file", "a.b"]);
});

test("both packages say the same of a refused expression [FR-004]", async () => {
  const set = await conformanceSet();
  const engine = await Engine.start(await nodeDuckDB());
  const expected: Expected = await set.json("tagged/expected.json");
  const database = await engine.attach(await set.bytes("tagged/kb.duckdb"));
  const kb = await KnowledgeBase.open(database, recorded(expected));
  const { query } = expected.cases[0]!;
  const search = (matches: string) =>
    kb.search(query, { filter: { text: { matches } } });
  const { expressions } = await set.json("refused/expected.json");
  assert.ok(expressions.length > 10);
  for (const { expression, message } of expressions) {
    await assert.rejects(search(expression), { code: "filter", message });
  }
  assert.ok((await search("\\p{L}+")).length > 0);
  await database.close();
});
