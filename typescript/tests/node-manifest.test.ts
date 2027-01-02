// Source: specs/203-typescript-notes/spec.md
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";

import { findManifest, readSettings } from "../src/node/manifest.ts";

test("the manifest and the environment give the settings [FR-001]", async (t) => {
  const root = realpathSync.native(mkdtempSync(path.join(tmpdir(), "manifest-")));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const file = path.join(root, ".duckdb-vectors.yaml");
  const read = (yaml: string, env = {}) => {
    writeFileSync(file, yaml);
    return readSettings(findManifest(root, {}), env);
  };

  await t.test("what is not given has its default [FR-001]", () => {
    const settings = read("");
    assert.equal(settings.pages, root);
    assert.equal(settings.database, path.join(root, "vectors.duckdb"));
    assert.equal(settings.work, path.join(root, ".duckdb-vectors"));
    assert.equal(settings.embeddings, "local:minishlab/potion-multilingual-128M");
    assert.deepEqual([settings.topK, settings.lockTimeout, settings.memory], [20, 10, undefined]);
  });

  await t.test("the sections, the variables and the paths [FR-001]", () => {
    const yaml = `title: " My base "
pages: \${FOLDER:-docs}
database: index/kb.duckdb
embeddings:
  model: hashing
  models_folder: models
prefix:
  fields: ["product: $.product.name"]
memory:
  folder: notes/agent
  write: yes
`;
    const settings = read(yaml);
    assert.equal(settings.title, "My base");
    assert.equal(settings.pages, path.join(root, "docs"));
    assert.equal(settings.modelsFolder, path.join(root, "models"));
    assert.deepEqual(settings.prefix, [{ label: "product", path: "$.product.name" }]);
    assert.deepEqual(settings.memory, {
      folder: path.join(root, "docs", "notes", "agent"),
      prefix: "file://notes/agent/",
      write: true,
    });
    assert.equal(read(yaml, { FOLDER: "other" }).pages, path.join(root, "other"));
  });

  await t.test("the environment wins over the file [FR-001]", () => {
    const env = {
      DUCKDB_VECTORS_DATABASE: path.join(root, "other.duckdb"),
      DUCKDB_VECTORS_EMBEDDINGS: "hashing:8",
      DUCKDB_VECTORS_TOP_K: "5",
      DUCKDB_VECTORS_LOCK_TIMEOUT: "1.5",
      DUCKDB_VECTORS_WORK: "",
    };
    const settings = read("database: kb.duckdb\ntop_k: 3\nwork: w\n", env);
    assert.equal(settings.database, path.join(root, "other.duckdb"));
    assert.deepEqual([settings.embeddings, settings.topK, settings.lockTimeout], ["hashing:8", 5, 1.5]);
    assert.equal(settings.work, path.join(root, "w"));
  });

  await t.test("a wrong manifest says what to correct [FR-001]", () => {
    for (const [yaml, message] of [
      ["page: docs", /yaml: page: Extra inputs are not permitted/],
      ["memory:\n  writes: true", /memory\.writes: Extra inputs/],
      ["memory:\n  write: maybe", /memory\.write: must be true or false/],
      ["memory:\n  folder: ../out", /memory\.folder: must be a folder under the pages/],
      ["memory: {folder: a}\nrecursive: false", /`recursive` is off in the manifest/],
      ["top_k: 0", /top_k: must be a whole number from 1/],
      ["pages: [a", /not valid YAML/],
      ["- a", /must be a mapping of keys/],
    ] as const) {
      assert.throws(() => read(yaml), { code: "manifest", message });
    }
    assert.throws(() => findManifest(path.join(root, "none"), {}), /manifest not found/);
  });

  await t.test("the memory does not follow a link [FR-001]", { skip: process.platform === "win32" }, () => {
    mkdirSync(path.join(root, "elsewhere"));
    symlinkSync(path.join(root, "elsewhere"), path.join(root, "linked"));
    assert.throws(() => read("memory: {folder: linked}"), { code: "outside" });
  });
});
