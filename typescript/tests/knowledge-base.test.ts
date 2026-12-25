// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import test from "node:test";

import { Engine } from "../src/engine.ts";
import { KnowledgeBase } from "../src/knowledge-base.ts";
import { conformanceSet } from "./conformance-set.ts";
import { nodeDuckDB } from "../src/node-duckdb.ts";
import { type Expected, recorded } from "./replay.ts";

const set = await conformanceSet();
const engine = await Engine.start(await nodeDuckDB());
const expected: Expected = await set.json("tagged/expected.json");
const attach = async (file: string) => engine.attach(await set.bytes(file));

test("a file is judged on its own tables [FR-002, FR-006]", async () => {
  const good = await attach("tagged/kb.duckdb");
  const kb = await KnowledgeBase.open(good, recorded(expected));
  for (const [file, code] of [
    ["old-schema", "schema"],
    ["no-index", "empty"],
    ["no-keywords", "keyword-index"],
    ["other-dimensions", "dimensions"],
  ]) {
    const bad = await attach(`refused/${file}.duckdb`);
    await assert.rejects(KnowledgeBase.open(bad, recorded(expected)), { code });
    await bad.close();
  }
  // And the other way round: a bad file does not spoil a good one.
  const bad = await attach("refused/old-schema.duckdb");
  const again = await attach("tagged/kb.duckdb");
  await KnowledgeBase.open(again, recorded(expected));
  assert.ok((await kb.search(expected.cases[0]!.query)).length > 0);
  await Promise.all([bad.close(), again.close(), good.close()]);
});

test("another model is refused with both names [FR-002, FR-017]", async () => {
  const database = await attach("tagged/kb.duckdb");
  const other = { ...recorded(expected), model: "fastembed:other" };
  await assert.rejects(KnowledgeBase.open(database, other), (error: Error) => {
    assert.match(error.message, /fastembed:other/);
    assert.ok(error.message.includes(expected.model));
    return true;
  });
  await database.close();
});

test("the vector of the question can be given [FR-007]", async () => {
  const database = await attach("tagged/kb.duckdb");
  const embed = () => Promise.reject(new Error("not to be asked"));
  const { model, dimensions } = expected;
  const kb = await KnowledgeBase.open(database, { model, dimensions, embed });
  const { query, embedding, results } = expected.cases[0]!;
  const hits = await kb.search(query, { topK: expected.top_k }, embedding);
  assert.equal(hits.length, results.length);
  await database.close();
});

test("documents of one name open on a page without https [FR-001, FR-009]", async (t) => {
  // A browser gives `crypto.subtle` to the pages in https, and to this computer.
  t.mock.getter(globalThis, "crypto", () => ({}));
  const database = await attach("twins/kb.duckdb");
  const kb = await KnowledgeBase.open(database, recorded(expected));
  const slugs = (await kb.documents()).map(({ slug }) => slug);
  assert.deepEqual(slugs.map((slug) => slug.replace(/[0-9a-f]{4}$/, "")), ["notes-", "notes-"]);
  await database.close();
});

test("a wrong number of results says what to correct [FR-010, FR-017]", async () => {
  const database = await attach("tagged/kb.duckdb");
  const kb = await KnowledgeBase.open(database, recorded(expected));
  for (const topK of [-1, 1.5, Number.NaN]) {
    const { query } = expected.cases[0]!;
    await assert.rejects(kb.search(query, { topK }), { code: "filter", message: /topK/ });
  }
  await database.close();
});

test("closing during a search leaves the others working [FR-006, FR-018]", async () => {
  const [a, b] = [await attach("tagged/kb.duckdb"), await attach("tagged/kb.duckdb")];
  const { query } = expected.cases[0]!;
  const lost = KnowledgeBase.open(a, recorded(expected)).then((kb) => kb.search(query));
  await Promise.allSettled([lost, a.close()]);
  const kb = await KnowledgeBase.open(b, recorded(expected));
  assert.ok((await kb.search(query)).length > 0);
  await b.close();
});

test("a file that was cut is refused at opening [FR-002, FR-018]", async () => {
  const bytes = await set.bytes("tagged/kb.duckdb");
  for (const share of [0.01, 0.1, 0.5]) {
    const cut = bytes.slice(0, bytes.length * share);
    const open = async () =>
      KnowledgeBase.open(await engine.attach(cut), recorded(expected));
    await assert.rejects(open(), { code: "schema", message: /build it again/ });
  }
});
