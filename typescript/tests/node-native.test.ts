// Source: specs/203-typescript-notes/spec.md
import assert from "node:assert/strict";
import path from "node:path";
import test from "node:test";

import { build } from "esbuild";

import type { Database } from "../src/engine.ts";
import { createFile, loadExtension, openFile, takeLock, transaction } from "../src/node/native.ts";
import { newBase } from "./memory-peer.ts";

const ROOT = path.resolve(import.meta.dirname, "..");

test("a missing extension says its name and its folder [FR-004]", async () => {
  const asked: string[] = [];
  const offline: Database = {
    async query(sql) {
      asked.push(sql);
      throw new Error("HTTP Error: Could not connect\nmore");
    },
    async close() {},
  };
  await assert.rejects(loadExtension(offline, "fts"), {
    code: "extension",
    message:
      /'fts' is missing, and it cannot be installed \(HTTP Error: Could not connect\)\. .*~\/\.duckdb\/extensions/,
  });
  assert.deepEqual(asked, ["LOAD fts", "INSTALL fts"]);
});

test("the package of the web pages has nothing of Node [FR-005]", async () => {
  for (const entry of ["src/index.ts", "src/worker.ts"]) {
    const { metafile } = await build({
      absWorkingDir: ROOT,
      entryPoints: [entry],
      bundle: true,
      write: false,
      metafile: true,
      platform: "browser",
      logLevel: "silent",
    });
    const files = Object.keys(metafile.inputs);
    const extra = files.filter((file) => /src\/node\/|node_modules\/(?:yaml|@duckdb\/node)/.test(file));
    assert.deepEqual(extra, []);
  }
});

test("one process does not take a lock or a file twice [FR-014]", async () => {
  const root = newBase();
  const free = await takeLock(root, 1);
  await assert.rejects(takeLock(root, 0.05), { code: "busy" });
  const waiting = takeLock(root, 5);
  free();
  (await waiting)();

  const file = path.join(root, "kb.duckdb");
  await createFile(file, 4, 1);
  const writer = await openFile(file, "write", 1);
  for (const mode of ["write", "read"] as const) {
    await assert.rejects(openFile(file, mode, 0.05), { code: "busy" });
  }
  await assert.rejects(
    transaction(writer, async () => {
      await writer.query("INSERT INTO index_state VALUES ('a', 'b')");
      throw new Error("stop");
    }),
    /stop/,
  );
  assert.deepEqual(await writer.query("SELECT 1 FROM index_state WHERE key = 'a'"), []);
  await writer.close();
  const readers = await Promise.all([1, 2].map(() => openFile(file, "read", 1)));
  for (const reader of readers) await reader.close();
  // A file that exists is not created again.
  await createFile(file, 4, 1);
});
