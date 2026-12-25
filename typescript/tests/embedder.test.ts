// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import test, { after } from "node:test";

import { type Fetch, StaticEmbedder } from "../src/embedder.ts";
import { writeModel } from "../src/model-files.ts";
import { DIMENSIONS, onnx, TABLE, writeSource } from "./small-model.ts";

const root = await mkdtemp(path.join(tmpdir(), "embedder-"));
after(() => rm(root, { recursive: true, force: true }));
const model = "fastembed:minishlab/small";
const source = path.join(root, "source");
await writeSource(source, { "model.onnx": onnx() });
const layouts = {
  whole: { model, layout: "range" },
  range: { model, layout: "range", maxFileSize: 32 },
  part: { model, layout: "files", maxFileSize: 32 },
} as const;
for (const [name, options] of Object.entries(layouts)) {
  await writeModel(source, path.join(root, name), options);
}

/** A host that serves the folder, and records what it is asked. */
function host({ ranges = true } = {}) {
  const asked: string[] = [];
  const get: Fetch = async (url, init) => {
    const range = new Headers(init?.headers).get("Range");
    asked.push(url + (range ? ` ${range}` : ""));
    const body = await readFile(path.join(root, url));
    const [start, end] = /(\d+)-(\d+)/.exec(range ?? "")?.slice(1).map(Number) ?? [];
    if (!ranges || start === undefined) return new Response(new Uint8Array(body));
    return new Response(new Uint8Array(body.subarray(start, end! + 1)), { status: 206 });
  };
  return { asked, get };
}

function mean(...rows: number[]): number[] {
  const at = (row: number, i: number) => TABLE[row * DIMENSIONS + i]!;
  const sum = [0, 1, 2, 3].map((i) => rows.reduce((total, row) => total + at(row, i), 0));
  return sum.map((value) => value / Math.hypot(...sum));
}

for (const layout of Object.keys(layouts)) {
  test(`a text is the mean of its tokens, layout ${layout} [FR-008]`, async () => {
    const embedder = await StaticEmbedder.open(layout, host().get);
    assert.equal(embedder.model, model);
    assert.equal(embedder.dimensions, DIMENSIONS);
    assert.deepEqual(await embedder.embed("Backup keys"), mean(2, 3));
    assert.deepEqual(await embedder.embed("page night page"), mean(5, 4, 5));
  });
}

test("unknown tokens are ignored, after the cut at 512 [FR-008]", async () => {
  const embedder = await StaticEmbedder.open("whole", host().get);
  assert.deepEqual(await embedder.embed("backup zzz"), mean(2));
  assert.deepEqual(await embedder.embed("zzz"), [0, 0, 0, 0]);
  assert.deepEqual(await embedder.embed(""), [0, 0, 0, 0]);
  const long = `${"zzz ".repeat(511)}backup ${"keys ".repeat(20)}`;
  assert.deepEqual(await embedder.embed(long), mean(2));
});

test("a row is asked once, and two questions share it [FR-006]", async () => {
  const { asked, get } = host();
  const embedder = await StaticEmbedder.open("range", get);
  const before = asked.length;
  await Promise.all([embedder.embed("backup keys"), embedder.embed("keys backup")]);
  await embedder.embed("backup");
  assert.deepEqual(asked.slice(before).sort(), [
    "range/table-00001.bin bytes=0-15",
    "range/table-00001.bin bytes=16-31",
  ]);
});

test("a host without partial requests is named, with the way out [FR-017]", async () => {
  const embedder = await StaticEmbedder.open("range", host({ ranges: false }).get);
  await assert.rejects(embedder.embed("backup"), {
    code: "start",
    message: /--layout files/,
  });
});

test("a download that failed can succeed later [FR-005]", async () => {
  const { get } = host();
  let broken = true;
  const embedder = await StaticEmbedder.open("part", async (url, init) => {
    if (broken && url.endsWith(".bin")) return new Response("", { status: 503 });
    return get(url, init);
  });
  await assert.rejects(embedder.embed("backup"), { code: "start", message: /503/ });
  broken = false;
  assert.deepEqual(await embedder.embed("backup"), mean(2));
  const offline: Fetch = () => Promise.reject(new TypeError("offline"));
  await assert.rejects(StaticEmbedder.open("part", offline), { code: "start" });
});

test("a page in place of a file of the model is named [FR-017, FR-018]", async () => {
  // Many sites answer an unknown address with their home page.
  const home: Fetch = async () => new Response("<!doctype html>");
  await assert.rejects(StaticEmbedder.open("part", home), {
    code: "start",
    message: /model\.json/,
  });
});
