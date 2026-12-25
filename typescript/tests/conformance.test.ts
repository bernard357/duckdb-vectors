// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import test from "node:test";

import { Engine } from "../src/engine.ts";
import { KnowledgeBase } from "../src/knowledge-base.ts";
import { conformanceSet } from "./conformance-set.ts";
import { nodeDuckDB } from "./node-duckdb.ts";
import { nearTies, recorded, replaySearches, type Expected } from "./replay.ts";

const CORPORA = ["tagged", "typed-metadata", "skos", "multilingual", "long"];

test("the answers are those of the Python package", async (t) => {
  const set = await conformanceSet();
  const engine = await Engine.start(await nodeDuckDB());
  const open = async (corpus: string) => {
    const expected: Expected = await set.json(`${corpus}/expected.json`);
    const database = await engine.attach(await set.bytes(`${corpus}/kb.duckdb`));
    return { expected, database, embedder: recorded(expected) };
  };

  for (const corpus of CORPORA) {
    await t.test(`${corpus}: questions without filter [FR-008, FR-009]`, async () => {
      const { expected, database, embedder } = await open(corpus);
      const report = await replaySearches(database, embedder, expected);
      assert.deepEqual(report.failures, []);
      assert.ok(report.cases > 0);
      // The vectors are those of Python: nothing can move.
      assert.equal(report.nearTies, 0);
      await database.close();
    });
  }

  await t.test("a hit holds the passage and its attributes [FR-009]", async () => {
    const { database, embedder } = await open("typed-metadata");
    const kb = await KnowledgeBase.open(database, embedder);
    const [hit] = await kb.search("who to page for an incident");
    const [row] = await database.query(
      "SELECT text, title, locator, position::INTEGER AS position FROM chunks WHERE chunk_id = ?",
      [hit!.chunk.chunkId],
    );
    const { chunkId: _, metadata, ...passage } = hit!.chunk;
    assert.deepEqual(passage, row);
    assert.equal(typeof metadata, "object");
    assert.ok("document" in metadata);
    await database.close();
  });

  await t.test("the number of results, 20 by default [FR-010]", async () => {
    const { expected, database, embedder } = await open("long");
    const kb = await KnowledgeBase.open(database, embedder);
    const { query } = expected.cases[0]!;
    assert.equal((await kb.search(query)).length, 20);
    assert.equal((await kb.search(query, { topK: 3 })).length, 3);
    assert.deepEqual(await kb.search(query, { topK: 0 }), []);
    await database.close();
  });

  await t.test("a ranking by meaning only [FR-010]", async () => {
    const { expected, database, embedder } = await open("tagged");
    const kb = await KnowledgeBase.open(database, embedder);
    const { query, vector_ranking } = expected.cases[0]!;
    const hits = await kb.search(query, { topK: 5, hybrid: false });
    assert.deepEqual(
      hits.map((hit) => hit.chunk.chunkId),
      vector_ranking.slice(0, 5),
    );
    assert.ok(hits.every((hit) => hit.textRank === null));
    await database.close();
  });

  await t.test("only near ties may change places [FR-008]", async () => {
    const { expected, database } = await open("tagged");
    const { embedding, vector_ranking } = expected.cases[0]!;
    const [first, second, ...others] = vector_ranking as [string, string];
    const swapped = [second, first, ...others];
    const near = (got: string[]) => nearTies(database, embedding, got, vector_ranking);
    assert.equal(await near(vector_ranking), true);
    assert.equal(await near(swapped), false);
    assert.equal(await near(vector_ranking.slice(1)), false);
    await database.close();
  });
});
