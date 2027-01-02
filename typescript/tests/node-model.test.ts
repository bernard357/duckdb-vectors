// Source: specs/203-typescript-notes/spec.md
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, rmSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";

import { fetchModel, openMemoryBase } from "../src/node/index.ts";
import { openModel } from "../src/node/model.ts";
import { newBase } from "./memory-peer.ts";
import { DIMENSIONS, safetensors, writeSource } from "./small-model.ts";

const NAME = "minishlab/potion-test";
const REVISION = "a".repeat(40);

test("a model is read in the folder of Python, or fetched on request [FR-003]", async (t) => {
  const models = mkdtempSync(path.join(tmpdir(), "models-"));
  const source = mkdtempSync(path.join(tmpdir(), "source-"));
  t.after(() => [models, source].forEach((one) => rmSync(one, { recursive: true, force: true })));
  await writeSource(source, { "model.safetensors": safetensors() });
  const asked: string[] = [];
  const hub = async (address: string) => {
    asked.push(address);
    if (address.includes("/api/")) {
      const names = [...readdirSync(source), "model.onnx", "README.md", "picture.png"];
      const siblings = names.map((rfilename) => ({ rfilename }));
      return Response.json({ sha: REVISION, siblings });
    }
    const file = path.join(source, address.split("/").at(-1)!);
    return new Response(existsSync(file) ? readFileSync(file) : "# Model");
  };

  await assert.rejects(openModel(`local:${NAME}`, models), {
    code: "model",
    message: /is not in .*: get it with fetchModel, or with `duckdb-vectors fetch-models/,
  });
  const folder = await fetchModel({ to: models, model: `local:${NAME}` }, hub);
  assert.deepEqual(readdirSync(folder).sort(), [
    ...["README.md", "model.safetensors", "tokenizer.json", "tokenizer_config.json"],
  ]);
  const embedder = await openModel(`local:${NAME}`, models);
  assert.equal(embedder.model, `fastembed:${NAME}`);
  assert.equal((await embedder.embed("backup keys")).length, DIMENSIONS);

  rmSync(path.join(folder, "model.safetensors"));
  await assert.rejects(openModel(`local:${NAME}`, models), { code: "model", message: /fetchModel/ });
  await fetchModel({ to: models, model: NAME }, hub);

  const before = asked.length;
  await fetchModel({ to: models, model: NAME }, hub);
  assert.equal(asked.length, before + 1, "a file was downloaded again");
  await assert.rejects(fetchModel({ to: models, model: "../x" }, hub), /not the name of a model/);
});

test("the embedder of the tests is the one of Python [FR-003]", async () => {
  const embedder = await openModel("local:hashing:4", undefined);
  assert.equal(embedder.model, "hashing:4");
  assert.ok(Math.abs(Math.hypot(...(await embedder.embed("a b c"))) - 1) < 1e-9);
  await assert.rejects(openModel("bedrock:titan", undefined), /Node cannot run the model/);
});

test("without its model, a call writes nothing [FR-003, FR-010]", async (t) => {
  const root = newBase();
  process.env["DUCKDB_VECTORS_EMBEDDINGS"] = `local:${NAME}`;
  process.env["DUCKDB_VECTORS_MODELS_FOLDER"] = path.join(root, "models");
  t.after(() => {
    delete process.env["DUCKDB_VECTORS_EMBEDDINGS"];
    delete process.env["DUCKDB_VECTORS_MODELS_FOLDER"];
  });
  const memory = await openMemoryBase({ manifest: root });
  const note = {
    text: "A note.",
    title: "Note",
    kind: "semantic" as const,
    keywords: ["a", "b", "c"],
    tags: ["t"],
    context: "A test.",
  };
  await assert.rejects(memory.remember({ notes: [note] }), { code: "model" });
  assert.deepEqual(readdirSync(root).sort(), [".duckdb-vectors.yaml", "pages"]);
  assert.ok(!existsSync(path.join(root, "pages", "memory")));
});
