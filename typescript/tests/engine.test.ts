// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import test from "node:test";

import { Engine, unreadable } from "../src/engine.ts";
import { conformanceSet } from "./conformance-set.ts";
import { nodeDuckDB } from "../src/node-duckdb.ts";

const LOCATORS = "SELECT DISTINCT locator FROM chunks ORDER BY locator";

test("one engine holds several databases", async (t) => {
  const set = await conformanceSet();
  const engine = await Engine.start(await nodeDuckDB());
  const open = async (corpus: string) =>
    engine.attach(await set.bytes(`${corpus}/kb.duckdb`));
  const documents = async (corpus: string) =>
    Object.keys((await set.json(`${corpus}/expected.json`)).documents).sort();

  await t.test("each one answers from its own tables [FR-001, FR-006]", async () => {
    const [tagged, skos] = [await open("tagged"), await open("skos")];
    for (const [database, corpus] of [
      [tagged, "tagged"],
      [skos, "skos"],
      [tagged, "tagged"],
    ] as const) {
      const rows = await database.query(LOCATORS);
      assert.deepEqual(rows.map((row) => row["locator"]), await documents(corpus));
    }
    await Promise.all([tagged.close(), skos.close()]);
  });

  await t.test("each one ranks by keyword as Python [FR-006, FR-008]", async () => {
    const [tagged, multilingual] = [await open("tagged"), await open("multilingual")];
    for (const [database, corpus] of [
      [tagged, "tagged"],
      [multilingual, "multilingual"],
    ] as const) {
      const { cases } = await set.json(`${corpus}/expected.json`);
      const { query, text_ranking } = cases[0];
      const rows = await database.query(
        `SELECT chunk_id FROM (
           SELECT chunk_id, fts_main_chunks.match_bm25(chunk_id, ?) AS score
           FROM chunks
         ) WHERE score IS NOT NULL
         ORDER BY round(score, 10) DESC, chunk_id LIMIT 40`,
        [query],
      );
      assert.ok(text_ranking.length > 0);
      assert.deepEqual(rows.map((row) => row["chunk_id"]), text_ranking);
    }
    await Promise.all([tagged.close(), multilingual.close()]);
  });

  await t.test("closing one leaves the other, and it can come back [FR-006]", async () => {
    const [tagged, skos] = [await open("tagged"), await open("skos")];
    await tagged.close();
    await tagged.close(); // Twice is harmless.
    await assert.rejects(tagged.query(LOCATORS), { code: "closed" });
    assert.equal((await skos.query(LOCATORS)).length, (await documents("skos")).length);
    const again = await open("tagged");
    assert.equal(
      (await again.query(LOCATORS)).length,
      (await documents("tagged")).length,
    );
    await Promise.all([again.close(), skos.close()]);
  });

  await t.test("a database is never written [FR-001]", async () => {
    const tagged = await open("tagged");
    await assert.rejects(tagged.query("DELETE FROM chunks"), /read-only/);
    await assert.rejects(tagged.query("CREATE TABLE more (a INTEGER)"), /read-only/);
    await tagged.close();
  });

  await t.test("bytes that are no database leave nothing behind [FR-005]", async () => {
    // A page of the site in place of a file: the address is wrong.
    const page = new TextEncoder().encode("<!doctype html>".repeat(2000));
    await assert.rejects(engine.attach(page), { code: "start" });
    await assert.rejects(engine.attach(new Uint8Array()), { code: "start" });
    const spoiled = await set.bytes("tagged/kb.duckdb");
    spoiled.fill(7, 20, 4000);
    await assert.rejects(engine.attach(spoiled), { code: "schema" });
    const tagged = await open("tagged");
    const rows = await tagged.query(
      "SELECT count(*)::INTEGER AS n FROM duckdb_databases() WHERE NOT internal",
    );
    // The database in memory that the engine starts with, and this one.
    assert.deepEqual(rows, [{ n: 2 }]);
    await tagged.close();
  });

  await t.test("a failed query leaves the database usable [FR-017]", async () => {
    const tagged = await open("tagged");
    await assert.rejects(tagged.query("SELECT nothing FROM chunks"));
    await assert.rejects(tagged.query("SELECT nothing FROM chunks WHERE ?", [1]));
    assert.ok((await tagged.query(LOCATORS)).length > 0);
    await tagged.close();
  });
});

test("a format that DuckDB-Wasm cannot read asks for an upgrade [FR-018]", () => {
  const reason =
    "Trying to read a database file with version number 99, but we can only read " +
    "versions between 64 and 68.";
  assert.equal(unreadable(new Error(reason)).code, "newer");
  assert.equal(unreadable(new Error("Corrupt database file")).code, "schema");
});
