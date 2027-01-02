// Source: specs/203-typescript-notes/spec.md
import assert from "node:assert/strict";
import { cpSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import test, { mock } from "node:test";

import { DuckDBInstance } from "@duckdb/node-api";

import { KnowledgeBaseError } from "../src/errors.ts";
import { type MemoryBase, openMemoryBase } from "../src/node/index.ts";
import { conformanceSet } from "./conformance-set.ts";

interface Call {
  tool: Exclude<keyof MemoryBase, "index_notes">;
  arguments: any;
  now: string;
  answer?: any;
  refused?: string;
}

/** The refusals that each package words in its own way. */
const OWN_WORDS = [/validation error/, /^unknown attribute/];

/** Without the times of the calls, and with the form of JSON. */
function comparable(answer: any): any {
  const { indexed_at, next_cursor, ...rest } = JSON.parse(JSON.stringify(answer));
  return { ...rest, indexed: Boolean(indexed_at), continues: Boolean(next_cursor) };
}

/** The same numbers, where the last digit of a score or of a vector may differ. */
function assertNear(got: any, expected: any, at: string): void {
  if (typeof expected === "number" && typeof got === "number") {
    assert.ok(Math.abs(got - expected) < 1e-6, `${at}: ${got} is not ${expected}`);
  } else if (typeof expected === "object" && expected !== null) {
    assert.deepEqual(Object.keys(got ?? {}), Object.keys(expected), at);
    for (const key of Object.keys(expected)) assertNear(got[key], expected[key], `${at}.${key}`);
  } else assert.equal(got, expected, at);
}

test("Node writes and answers as Python [FR-006, FR-008, FR-009, FR-012]", async (t) => {
  const set = await conformanceSet();
  const { calls, left } = (await set.json("writes/expected.json")) as { calls: Call[]; left: any };
  const base = set.path("writes/base");
  cpSync(set.path("writes/start"), base, { recursive: true, preserveTimestamps: true });
  const memory = await openMemoryBase({ manifest: base });

  for (const [index, call] of calls.entries()) {
    const name = `${index} ${call.tool} ${JSON.stringify(call.arguments).slice(0, 60)}`;
    await t.test(`${name} [FR-006, FR-008, FR-009]`, async () => {
      mock.timers.enable({ apis: ["Date"], now: new Date(call.now) });
      try {
        const answered = memory[call.tool](call.arguments);
        if (call.refused === undefined) {
          assertNear(comparable(await answered), comparable(call.answer), call.tool);
          return;
        }
        const error = await answered.then(() => undefined, (one: unknown) => one);
        assert.ok(error instanceof KnowledgeBaseError, `${error} is not a refusal`);
        const own = OWN_WORDS.some((words) => words.test(call.refused!));
        if (!own) assert.equal(error.message, call.refused);
      } finally {
        mock.timers.reset();
      }
    });
  }

  await t.test("the same files [FR-010, FR-011]", () => {
    const folder = path.join(base, "pages", "memory");
    const names = readdirSync(folder, { recursive: true, withFileTypes: true })
      .filter((entry) => entry.isFile())
      .map((entry) => path.relative(base, path.join(entry.parentPath, entry.name)))
      .map((name) => name.split(path.sep).join("/"));
    assert.deepEqual(names.sort(), Object.keys(left.files).sort());
    for (const name of names) {
      assert.equal(readFileSync(path.join(base, name), "utf8"), left.files[name], name);
    }
  });

  const instance = await DuckDBInstance.create(path.join(base, "vectors.duckdb"), {
    access_mode: "READ_ONLY",
  });
  const connection = await instance.connect();
  const query = async (sql: string) => (await connection.runAndReadAll(sql)).getRowObjectsJS();

  await t.test("the same rows and attributes [FR-012]", async () => {
    const rows = await query(
      `SELECT * EXCLUDE (stamped_at, metadata), metadata::VARCHAR AS metadata
       FROM chunks ORDER BY chunk_id`,
    );
    assertNear(rows, left.rows, "rows");
    const attributes = await query("FROM chunk_attributes ORDER BY ALL");
    assertNear(attributes.map(Object.values), left.attributes, "attributes");
  });

  await t.test("the same state [FR-007, FR-012]", async () => {
    const rows = await query("FROM index_state");
    const state = Object.fromEntries(rows.map((row) => [row["key"], row["value"]])) as any;
    for (const key of ["embedding_model", "projection", "memory_prefix", "keyword_index", "keyword_fields"]) {
      assert.equal(state[key], left.state[key], key);
    }
    const files = (raw: string) => {
      const record = JSON.parse(raw);
      for (const held of Object.values<any>(record.files)) {
        // The time of a file is the one of its copy.
        for (const stamp of Object.values<any>(held)) stamp?.splice(1, 1);
      }
      return { ...record, changed_at: "" };
    };
    assert.deepEqual(files(state.indexed_files), files(left.state.indexed_files));
  });
  connection.closeSync();
  instance.closeSync();
});
