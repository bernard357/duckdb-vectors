// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import test from "node:test";

import { Engine } from "../src/engine.ts";
import { FIELDS } from "../src/filters.ts";
import { fuse, KnowledgeBase } from "../src/knowledge-base.ts";
import { conformanceSet } from "./conformance-set.ts";
import { nodeDuckDB } from "../src/node-duckdb.ts";
import {
  type Expected,
  nearTies,
  recorded,
  replayReads,
  replaySearches,
} from "./replay.ts";

const CORPORA = [
  "tagged",
  "typed-metadata",
  "skos",
  "multilingual",
  "long",
  "twins",
  "codes",
  "memory",
];

test("the answers are those of the Python package [FR-025, FR-026]", async (t) => {
  const set = await conformanceSet();
  const engine = await Engine.start(await nodeDuckDB());
  const open = async (corpus: string) => {
    const expected: Expected = await set.json(`${corpus}/expected.json`);
    const database = await engine.attach(await set.bytes(`${corpus}/kb.duckdb`));
    return { expected, database, embedder: recorded(expected) };
  };

  for (const corpus of CORPORA) {
    await t.test(`${corpus}: questions and filters [FR-008, FR-009, FR-011]`, async () => {
      const { expected, database, embedder } = await open(corpus);
      const report = await replaySearches(database, embedder, expected);
      assert.deepEqual(report.failures, []);
      assert.ok(report.cases > 0);
      const filtered = expected.cases.some((one) => one.filter);
      assert.equal(filtered, ["typed-metadata", "skos", "memory"].includes(corpus));
      await database.close();
    });
  }

  for (const corpus of CORPORA) {
    await t.test(`${corpus}: documents, attributes and readings [FR-013, FR-014, FR-015, FR-016]`, async () => {
      const { expected, database } = await open(corpus);
      assert.ok(expected.reads.length > 0);
      assert.deepEqual(await replayReads(database, expected), []);
      await database.close();
    });
  }

  await t.test("a cut reading goes on to the end of the document [FR-015]", async () => {
    const { expected, database, embedder } = await open("long");
    const kb = await KnowledgeBase.open(database, embedder);
    const whole = await kb.read("journal", { maxBytes: 5_000_000, lineNumbers: false });
    assert.equal(whole.truncated, false);
    const parts = [await kb.read("journal", { lineNumbers: false })];
    while (parts.at(-1)!.truncated) {
      const fromLine = parts.at(-1)!.nextFromLine;
      parts.push(await kb.read("journal", { fromLine, lineNumbers: false }));
    }
    assert.equal(parts.length, 2);
    assert.equal(parts.map((part) => part.text).join("\n"), whole.text);
    assert.ok(expected.documents["file://journal.md"]);
    await database.close();
  });

  await t.test("a hit gives the reference to read [FR-014]", async () => {
    const { expected, database, embedder } = await open("tagged");
    const kb = await KnowledgeBase.open(database, embedder);
    for (const hit of await kb.search(expected.cases[0]!.query)) {
      const { text, fragment } = await kb.read(hit.fragment, { lineNumbers: false });
      assert.equal(fragment, hit.fragment);
      assert.ok(text.startsWith(hit.chunk.text.split("\n")[0]!));
    }
    await database.close();
  });

  await t.test("a wrong reading says what to correct [FR-014, FR-017]", async () => {
    const { database, embedder } = await open("tagged");
    const kb = await KnowledgeBase.open(database, embedder);
    const refused = (message: RegExp) => ({ code: "reference", message });
    await assert.rejects(kb.read("data-retention#99"), refused(/2 passages/));
    await assert.rejects(kb.read("data-retention#0"), refused(/start at 1/));
    await assert.rejects(kb.read("data-retention.md:99"), refused(/2 passages/));
    await assert.rejects(kb.read("data-retentoin"), refused(/data-retention/));
    for (const options of [{ fromLine: 0 }, { maxLines: 1.5 }, { maxBytes: -1 }]) {
      const [name] = Object.keys(options);
      await assert.rejects(
        kb.read("data-retention", options),
        refused(new RegExp(name!)),
      );
    }
    await database.close();
  });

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
    const { query, embedding } = expected.cases[0]!;
    const hits = await kb.search(query, { topK: 5, hybrid: false });
    assert.deepEqual(
      hits.map((hit) => hit.chunk.chunkId),
      await kb.vectorRanking(embedding, 5),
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

    // Python on another processor can swap two passages at the same distance. The
    // swap starts from the order of the SDK, since Python's may already have it.
    const kb = await KnowledgeBase.open(database, recorded(expected));
    let tied = 0;
    for (const one of expected.cases.filter((one) => one.filter === null)) {
      const own = await kb.vectorRanking(one.embedding, expected.top_k * 4);
      const hits = await kb.search(one.query, { topK: own.length * 2 });
      const cited = new Map(hits.map((hit) => [hit.chunk.chunkId, hit.fragment]));
      for (let i = 1; i < own.length; i++) {
        const other = [...own];
        [other[i - 1], other[i]] = [other[i]!, other[i - 1]!];
        if (!(await nearTies(database, one.embedding, other, own))) continue;
        tied++;
        const results = fuse(other, one.text_ranking)
          .slice(0, expected.top_k)
          .map(([id, score]) => ({
            chunk_id: id,
            fragment: cited.get(id)!,
            score,
            vector_rank: null,
            text_rank: null,
          }));
        const swapped = { ...one, vector_ranking: other, results };
        const elsewhere = { ...expected, cases: [swapped] };
        const report = await replaySearches(database, recorded(expected), elsewhere);
        assert.deepEqual([report.failures, report.nearTies], [[], 1]);
        break;
      }
    }
    assert.ok(tied > 0);
    await database.close();
  });

  await t.test("the filters that Python refuses [FR-012]", async () => {
    const { filters_on, filters } = await set.json("refused/expected.json");
    const { expected, database, embedder } = await open(filters_on);
    const kb = await KnowledgeBase.open(database, embedder);
    assert.ok(filters.length > 20);
    for (const filter of filters) {
      const search = kb.search(expected.cases[0]!.query, { filter });
      await assert.rejects(search, { code: "filter" }, JSON.stringify(filter));
    }
    await database.close();
  });

  await t.test("every attribute works in a filter as it is listed [FR-013]", async () => {
    for (const corpus of ["typed-metadata", "skos"]) {
      const { expected, database, embedder } = await open(corpus);
      const kb = await KnowledgeBase.open(database, embedder);
      const { query } = expected.cases[0]!;
      const listed = await kb.attributes();
      assert.ok(listed.length > FIELDS.size);
      for (const { name, types } of listed.slice(FIELDS.size)) {
        for (const filter of [{ [name]: { exists: true } }, { [name]: { type: types[0]! } }]) {
          assert.ok((await kb.search(query, { filter })).length > 0, name);
        }
      }
      await database.close();
    }
  });

  const { files }: { files: { file: string; error: string | null }[] } =
    await set.json("refused/expected.json");
  const { model, dimensions }: Expected = await set.json("tagged/expected.json");
  const embedder = { model, dimensions, embed: async () => [] };
  for (const { file, error } of files) {
    const verb = error ? `refused, code ${error}` : "accepted";
    await t.test(`${file} is ${verb} [FR-002, FR-003, FR-018]`, async () => {
      const database = await engine.attach(await set.bytes(`refused/${file}`));
      const opening = KnowledgeBase.open(database, embedder);
      if (error) {
        const remedy = error === "newer" ? /upgrade the SDK/ : /build it again/;
        await assert.rejects(opening, { code: error, message: remedy });
      } else assert.ok((await opening).documents().length > 0);
      await database.close();
    });
  }
});
