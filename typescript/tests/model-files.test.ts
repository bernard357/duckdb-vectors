// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import { mkdir, mkdtemp, readdir, readFile, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import test, { after } from "node:test";

import { findLicence, findModel, findTable, writeModel } from "../src/model-files.ts";
import { DIMENSIONS, onnx, safetensors, TABLE, WORDS, writeSource } from "./small-model.ts";

const root = await mkdtemp(path.join(tmpdir(), "model-"));
after(() => rm(root, { recursive: true, force: true }));
const model = "fastembed:minishlab/small";
const ROW = DIMENSIONS * 4;
const windows = process.platform === "win32";

async function table(folder: string): Promise<Buffer> {
  const parts = (await readdir(folder)).filter((name) => name.endsWith(".bin")).sort();
  return Buffer.concat(
    await Promise.all(parts.map((name) => readFile(path.join(folder, name)))),
  );
}

for (const [format, files] of [
  ["model.safetensors", { "model.safetensors": safetensors() }],
  ["model.onnx", { "model.onnx": onnx() }],
] as const) {
  test(`the table of ${format} is cut in files [FR-022, FR-023]`, async () => {
    const [source, output] = [path.join(root, format), path.join(root, `${format}-out`)];
    await writeSource(source, files);
    const options = { model, layout: "files", maxFileSize: 2 * ROW + 1 } as const;
    assert.deepEqual(await writeModel(source, output, options), {
      model,
      dimensions: DIMENSIONS,
      rows: WORDS.length,
      rowsPerPart: 2,
      access: "part",
    });
    assert.deepEqual(await table(output), Buffer.from(TABLE.buffer));
    assert.equal((await readFile(path.join(output, "table-00002.bin"))).length, 2 * ROW);
    const written = await readFile(path.join(output, "tokenizer.json"), "utf8");
    assert.ok(!written.includes("\n"));
  });
}

test("a small model is one file, unless a size is given [FR-023]", async () => {
  const source = path.join(root, "whole");
  await writeSource(source, { "model.onnx": onnx() });
  const write = (name: string, options: { maxFileSize?: number }) =>
    writeModel(source, path.join(root, name), { model, layout: "range", ...options });
  assert.equal((await write("whole-out", {})).access, "whole");
  assert.equal((await write("range-out", { maxFileSize: 40 })).access, "range");
  await assert.rejects(write("tiny-out", { maxFileSize: 8 }), /16 bytes or more/);
});

test("a model that is not a table of tokens is refused [FR-022]", async () => {
  for (const [name, files] of Object.entries({
    "two-matrices": { "model.onnx": onnx(2) },
    "two-tensors": { "model.safetensors": safetensors(2) },
    nothing: {},
  })) {
    const source = path.join(root, name);
    await writeSource(source, files as Record<string, Buffer>);
    await assert.rejects(
      writeModel(source, path.join(root, `${name}-out`), { model, layout: "range" }),
      /holds no table of tokens/,
    );
    assert.ok(!(await readdir(root)).includes(`${name}-out`));
  }
});

test("a model is found in the folder of fetch-models [FR-022]", async () => {
  const models = path.join(root, "models");
  const revision = path.join("models--minishlab--small-ONNX", "snapshots", "abc");
  await writeSource(path.join(models, revision), { "model.onnx": onnx() });
  assert.equal(
    await findModel(models, "fastembed:Minishlab/Small"),
    path.join(models, revision),
  );
  await assert.rejects(findModel(models, "fastembed:other/model"), /fetch-models/);
});

test("the revision that holds the table is used [FR-022]", async () => {
  // The licence can come later, with another revision of the same model.
  const snapshots = path.join(root, "later", "models--minishlab--small", "snapshots");
  await mkdir(path.join(snapshots, "aaa"), { recursive: true });
  await writeFile(path.join(snapshots, "aaa", "README.md"), "license: mit");
  await writeSource(path.join(snapshots, "bbb"), { "model.onnx": onnx() });
  const models = path.join(root, "later");
  assert.equal(await findModel(models, model), path.join(snapshots, "bbb"));
  assert.equal(await findLicence(models, model), "license: mit");
  await writeFile(path.join(snapshots, "bbb", "LICENSE"), "MIT License");
  assert.equal(await findLicence(models, model), "MIT License");
});

test("a link that leads nowhere is not a model [FR-022]", { skip: windows }, async () => {
  // What is left of a cache when the system cleaned its largest files.
  const models = path.join(root, "cleaned");
  const gone = path.join(models, "models--minishlab--small-onnx", "snapshots", "aaa");
  await mkdir(gone, { recursive: true });
  await symlink(path.join(root, "gone", "weights"), path.join(gone, "model.onnx"));
  const whole = path.join(models, "models--minishlab--small", "snapshots", "bbb");
  await writeSource(whole, { "model.safetensors": safetensors() });
  assert.equal(await findModel(models, model), whole);
  await assert.rejects(findTable(gone), /holds no table of tokens/);
});

test("a model that is cut is refused before anything is written [FR-022]", async () => {
  const source = path.join(root, "cut");
  await writeSource(source, { "model.safetensors": safetensors().subarray(0, -4) });
  const output = path.join(root, "cut-out");
  await assert.rejects(writeModel(source, output, { model, layout: "range" }), /is cut/);
  assert.ok(!(await readdir(root)).includes("cut-out"));
});
