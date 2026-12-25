// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import { mkdir, mkdtemp, readdir, readFile, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import test, { after } from "node:test";

import { buildWorker } from "../scripts/worker.ts";
import { main } from "../src/cli.ts";
import { type Fetch, StaticEmbedder } from "../src/embedder.ts";
import { Engine } from "../src/engine.ts";
import { KnowledgeBase } from "../src/knowledge-base.ts";
import { nodeDuckDB } from "../src/node-duckdb.ts";
import { conformanceSet } from "./conformance-set.ts";
import { safetensors, writeSource } from "./small-model.ts";

const root = await mkdtemp(path.join(tmpdir(), "site-"));
after(() => rm(root, { recursive: true, force: true }));
const set = await conformanceSet();
const parts = path.join(root, "parts");
await buildWorker(parts);

// The set is built by `hashing:384`: a table of this width stands for its model.
const models = path.join(root, "models");
const snapshot = path.join(models, "models--384", "snapshots", "abc");
await writeSource(snapshot, { "model.safetensors": safetensors(1, 384) });
await writeFile(path.join(snapshot, "README.md"), "---\nlicense: mit\n---\n");
const ROW = 384 * 4;

const FILES = [
  "LICENSES.txt",
  "engine/duckdb-base.wasm",
  "engine/duckdb-browser-base.worker.js",
  "knowledge.duckdb",
  "model/model.json",
  "model/table-00000.bin",
  "model/tokenizer.json",
  "model/tokenizer_config.json",
  "worker.js",
];

async function files(folder: string): Promise<string[]> {
  const found = await readdir(folder, { recursive: true, withFileTypes: true });
  return found
    .filter((one) => one.isFile())
    .map((one) => path.relative(folder, path.join(one.parentPath, one.name)))
    .map((one) => one.replaceAll(path.sep, "/"))
    .sort();
}

async function database(file: string, folder = root): Promise<string> {
  const target = path.join(folder, path.basename(file));
  await mkdir(folder, { recursive: true });
  await writeFile(target, await set.bytes(file));
  return target;
}

async function run(...args: string[]) {
  const said: string[] = [];
  const say = (line: string) => void said.push(line);
  const code = await main(args, { parts, say, warn: say });
  return { code, text: said.join("\n") };
}

const good = await database("tagged/kb.duckdb");
const prepare = (output: string, ...options: string[]) =>
  run(good, "--model", models, "--output", output, ...options);

test("a folder holds all that a page needs [FR-022]", async () => {
  const output = path.join(root, "public", "knowledge");
  const { code, text } = await prepare(output);
  assert.equal(code, 0, text);
  assert.deepEqual(await files(output), FILES);
  assert.deepEqual(
    await readFile(path.join(output, "knowledge.duckdb")),
    await readFile(good),
  );
  for (const said of ["knowledge/knowledge.duckdb", "knowledge/model/", "knowledge/engine/"]) {
    assert.ok(text.includes(`"${said}"`), text);
  }
  assert.match(text, /knowledge\/worker\.js/);
  assert.match(text, /first load.* MB/i);
  // Without a limit from the developer, the engine is worth a word: hosts have one.
  assert.match(text, /engine\/duckdb-base\.wasm.*33\.7 MB/);
});

test("the licences of the parts made by others are there [FR-022]", async () => {
  const output = path.join(root, "licences");
  assert.equal((await prepare(output)).code, 0);
  const text = await readFile(path.join(output, "LICENSES.txt"), "utf8");
  for (const part of [
    /@duckdb\/duckdb-wasm 1\.33.*MIT/,
    /Stichting DuckDB Foundation/,
    /@huggingface\/tokenizers .*Apache-2\.0/,
    /apache-arrow .*Apache-2\.0/,
    /flatbuffers .*Apache-2\.0/,
    /tslib .*0BSD/,
    /hashing:384/,
    /license: mit/,
  ]) {
    assert.match(text, part);
  }
});

test("a model without its licence is said [FR-022]", async () => {
  const bare = path.join(root, "bare");
  const folder = path.join(bare, "models--384", "snapshots", "abc");
  await writeSource(folder, { "model.safetensors": safetensors(1, 384) });
  const output = path.join(root, "bare-out");
  const { code, text } = await run(good, "--model", bare, "--output", output);
  assert.equal(code, 0);
  assert.match(text, /no licence.*fetch-models/i);
  assert.match(await readFile(path.join(output, "LICENSES.txt"), "utf8"), /no licence/i);
});

test("both layouts give the same answers [FR-023]", async () => {
  const engine = await Engine.start(await nodeDuckDB());
  const answers: unknown[] = [];
  for (const [layout, access] of [
    ["range", "range"],
    ["files", "part"],
  ] as const) {
    const output = path.join(root, `layout-${layout}`);
    const { code, text } = await prepare(output, "--layout", layout, "--max-file-size", "4KB");
    assert.equal(code, 0, text);
    let ranges = 0;
    const get: Fetch = async (url, init) => {
      const bytes = await readFile(String(url));
      const range = /bytes=(\d+)-(\d+)/.exec(new Headers(init?.headers).get("Range") ?? "");
      if (!range) return new Response(bytes);
      ranges++;
      const body = bytes.subarray(Number(range[1]), Number(range[2]) + 1);
      return new Response(body, { status: 206 });
    };
    const embedder = await StaticEmbedder.open(`${path.join(output, "model")}/`, get);
    const file = await readFile(path.join(output, "knowledge.duckdb"));
    const kb = await KnowledgeBase.open(await engine.attach(new Uint8Array(file)), embedder);
    answers.push(await kb.search("backup keys"));
    const { access: written } = JSON.parse(
      await readFile(path.join(output, "model", "model.json"), "utf8"),
    );
    assert.equal(written, access);
    assert.equal(ranges > 0, layout === "range");
  }
  assert.ok((answers[0] as unknown[]).length > 0);
  assert.deepEqual(answers[0], answers[1]);
});

test("a limit holds for the model, and names the other files [FR-023]", async () => {
  const output = path.join(root, "limit");
  const { code, text } = await prepare(output, "--max-file-size", "4kb");
  assert.equal(code, 0, text);
  const tables = (await files(output)).filter((name) => name.endsWith(".bin"));
  assert.equal(tables.length, 3);
  for (const name of await files(output)) {
    const { size } = await stat(path.join(output, name));
    const named = text.split("\n").some((line) => line.includes(name) && /B$/.test(line));
    assert.equal(named, size > 4000, `${name}, ${size} bytes`);
    if (tables.includes(name)) assert.ok(size <= 4000);
  }
});

test("what the SDK refuses is refused, and nothing is written [FR-024]", async () => {
  const former = path.join(root, "former");
  assert.equal((await prepare(former)).code, 0);
  const before = await files(former);
  for (const [name, message] of [
    ["old-schema", /build it again/],
    ["newer-schema", /upgrade the SDK/],
    ["stale-keywords", /keyword index/],
    ["other-dimensions", /dimensions/],
    ["other-model", /other:model.*fetch-models/],
  ] as const) {
    const bad = await database(`refused/${name}.duckdb`);
    const output = path.join(root, `refused-${name}`);
    const first = await run(bad, "--model", models, "--output", output);
    assert.equal(first.code, 1, name);
    assert.match(first.text, message);
    await assert.rejects(stat(output), { code: "ENOENT" });
    assert.equal((await run(bad, "--model", models, "--output", former)).code, 1);
  }
  assert.deepEqual(await files(former), before);
  const { size } = await stat(path.join(former, "knowledge.duckdb"));
  assert.equal(size, (await stat(good)).size);
});

test("a wrong file or size is refused before anything is written [FR-022, FR-023]", async () => {
  const output = path.join(root, "wrong");
  const page = path.join(root, "page.duckdb");
  await writeFile(page, "<!doctype html>".repeat(100));
  for (const [args, message] of [
    [[page, "--model", models], /not a DuckDB file/],
    [[path.join(root, "none.duckdb"), "--model", models], /none\.duckdb/],
    [[good, "--model", path.join(root, "none")], /none/],
    [[good, "--model", models, "--max-file-size", `${ROW - 1}B`], /1536 bytes or more/],
  ] as [string[], RegExp][]) {
    const { code, text } = await run(...args, "--output", output);
    assert.equal(code, 1, text);
    assert.match(text, message);
    await assert.rejects(stat(output), { code: "ENOENT" });
  }
});

test("only a former output is replaced [FR-022]", async () => {
  const output = path.join(root, "again");
  assert.equal((await prepare(output, "--max-file-size", "2KB")).code, 0);
  assert.equal((await files(output)).filter((name) => name.endsWith(".bin")).length, 6);
  await writeFile(path.join(output, ".DS_Store"), ""); // The Finder adds one.
  // The database can be the one of the former output.
  const again = path.join(output, "knowledge.duckdb");
  const { code, text } = await run(again, "--model", models, "--output", output);
  assert.equal(code, 0, text);
  assert.deepEqual(await files(output), [".DS_Store", ...FILES]);

  await writeFile(path.join(output, "model", "notes.md"), "mine");
  const before = await files(output);
  const refused = await prepare(output);
  assert.equal(refused.code, 1);
  assert.match(refused.text, /model\/notes\.md/);
  assert.deepEqual(await files(output), before);

  // Files with the same names, that the command did not write.
  const own = path.join(root, "own");
  await database("tagged/kb.duckdb", own);
  await writeFile(path.join(own, "knowledge.duckdb"), "mine");
  await rm(path.join(own, "kb.duckdb"));
  assert.equal((await prepare(own)).code, 1);
  assert.equal(await readFile(path.join(own, "knowledge.duckdb"), "utf8"), "mine");
  assert.equal((await run(good, "--model", models, "--output", good)).code, 1);
});

test("wrong arguments give the usage and the code 2 [FR-022]", async () => {
  const output = path.join(root, "unused");
  for (const args of [
    [],
    [good],
    [good, "--model", models],
    [good, "--output", output],
    [good, good, "--model", models, "--output", output],
    [good, "--model", models, "--output", output, "--layout", "zip"],
    [good, "--model", models, "--output", output, "--max-file-size", "many"],
    [good, "--model", models, "--output", output, "--max-file-size", "0"],
    [good, "--modle", models, "--output", output],
  ]) {
    const { code, text } = await run(...args);
    assert.equal(code, 2, args.join(" "));
    assert.match(text, /Usage: duckdb-vectors-site/);
  }
  await assert.rejects(stat(output), { code: "ENOENT" });
  assert.equal((await run("--help")).code, 0);
});
