/** The model of the vectors, from the folder that Python uses. */
import { createHash } from "node:crypto";
import { closeSync, createWriteStream, existsSync, openSync, readFileSync, readSync } from "node:fs";
import { mkdir, rename, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { Readable } from "node:stream";
import { pipeline } from "node:stream/promises";

import { type Fetch, StaticEmbedder } from "../embedder.ts";
import { KnowledgeBaseError } from "../errors.ts";
import { findModel, findTable } from "../model-files.ts";
import { LAYOUT_FILE, type ModelLayout, TOKENIZER_FILES } from "../model-layout.ts";
import type { Embedder } from "../types.ts";
import { DEFAULT_MODEL } from "./manifest.ts";
import { words } from "./python.ts";

/** The model that a file records for a value of `embeddings`, or nothing. */
function identifierOf(spec: string): string | undefined {
  const [provider, ...rest] = spec.split(":");
  const name = rest.join(":");
  if (provider === "local" && /^hashing(?::|$)/.test(name)) return identifierOf(name);
  if (provider === "hashing") return `hashing:${name || 384}`;
  if (provider === "local" || provider === "fastembed") {
    return `fastembed:${name || DEFAULT_MODEL}`;
  }
  return undefined;
}

/** A model as the manifest names it. */
export function display(model: string): string {
  return model.replace(/^fastembed:/, "local:").replace(/^hf:/, "huggingface:");
}

/**
 * Opens the model of a knowledge base. Nothing is downloaded: a program that wants
 * the model calls `fetchModel`.
 */
export async function openModel(spec: string, folder: string | undefined): Promise<Embedder> {
  const model = identifierOf(spec);
  if (model === undefined) {
    throw refuse(
      `Node cannot run the model ${spec}: it runs static models, such as ` +
        `local:${DEFAULT_MODEL}. Use the Python package with this one`,
    );
  }
  if (model.startsWith("hashing:")) return new HashingEmbedder(Number(model.slice(8)));
  const models = folder ?? defaultFolder();
  let source: string;
  try {
    source = await findModel(models, model);
    const tables = ["model.safetensors", "model.onnx"];
    if (!tables.some((name) => existsSync(path.join(source, name)))) {
      throw new Error(`${source} is not complete`);
    }
  } catch (cause) {
    throw refuse(
      `The model ${display(model)} is not in ${models}: get it with fetchModel, or with ` +
        `\`duckdb-vectors fetch-models ${display(model)} --to ${models}\``,
      cause,
    );
  }
  try {
    return await openFolder(source, model);
  } catch (cause) {
    const reason = cause instanceof Error ? cause.message : String(cause);
    throw refuse(`The model ${display(model)} cannot be used: ${reason}`, cause);
  }
}

/** Where fastembed keeps its models when the manifest names no folder. */
function defaultFolder(): string {
  return process.env["FASTEMBED_CACHE_PATH"] || path.join(tmpdir(), "fastembed_cache");
}

/** The embedder of the web pages, which reads the rows in the file of the model. */
async function openFolder(source: string, model: string): Promise<Embedder> {
  const { name, table } = await findTable(source);
  const layout: ModelLayout = {
    model,
    dimensions: table.dimensions,
    rows: table.rows,
    rowsPerPart: table.rows,
    access: "range",
  };
  const get: Fetch = async (address, init) => {
    const wanted = address.slice(address.lastIndexOf("/") + 1);
    if (wanted === LAYOUT_FILE) return Response.json(layout);
    if ((TOKENIZER_FILES as readonly string[]).includes(wanted)) {
      return new Response(readFileSync(path.join(source, wanted)));
    }
    const range = new Headers(init?.headers).get("Range")!;
    const [first, last] = range.replace("bytes=", "").split("-").map(Number) as [number, number];
    const bytes = new Uint8Array(last - first + 1);
    const file = openSync(path.join(source, name), "r");
    try {
      readSync(file, bytes, 0, bytes.length, table.start + first);
    } finally {
      closeSync(file);
    }
    return new Response(bytes, { status: 206 });
  };
  return StaticEmbedder.open("model", get);
}

/** The embedder of the tests of Python: no model, and no meaning either. */
class HashingEmbedder implements Embedder {
  readonly model: string;
  readonly dimensions: number;

  constructor(dimensions: number) {
    this.model = `hashing:${dimensions}`;
    this.dimensions = dimensions;
  }

  async embed(text: string): Promise<number[]> {
    const vector = new Array<number>(this.dimensions).fill(0);
    for (const word of words(text.toLowerCase())) {
      const digest = createHash("sha256").update(word).digest();
      vector[digest.readUInt32BE() % this.dimensions]! += digest[4]! & 1 ? 1 : -1;
    }
    const norm = Math.sqrt(vector.reduce((sum, value) => sum + value * value, 0)) || 1;
    return vector.map((value) => value / norm);
  }
}

const HUB = "https://huggingface.co";
const WANTED = /^(?:model\.(?:safetensors|onnx)|[\w-]+\.json|README\.md|LICEN[CS]E.*)$/i;

export interface FetchModelOptions {
  /** Where to put the model: `models_folder` in the manifest. */
  to: string;
  /** `minishlab/potion-multilingual-128M` by default, which has 500 MB. */
  model?: string;
}

/**
 * Downloads a static model from Hugging Face, for a program that asks for it. A
 * model that is there already is not downloaded again. It gives its folder.
 */
export async function fetchModel(
  { to, model = DEFAULT_MODEL }: FetchModelOptions,
  get: Fetch = fetch,
): Promise<string> {
  const name = model.replace(/^(?:local|fastembed):/, "");
  if (!/^\w[\w.-]*\/\w[\w.-]*$/.test(name)) throw refuse(`${model} is not the name of a model`);
  const read = async (address: string) => {
    const response = await get(address);
    if (!response.ok) throw refuse(`${address} answered ${response.status}`);
    return response;
  };
  const known = (await (await read(`${HUB}/api/models/${name}`)).json()) as {
    sha: string;
    siblings: { rfilename: string }[];
  };
  if (!/^[0-9a-f]{40}$/.test(known.sha)) throw refuse(`${HUB} gave no revision of ${name}`);
  const files = known.siblings.map((one) => one.rfilename).filter((one) => WANTED.test(one));
  // One table is enough, and the other format holds the same one.
  const tables = files.filter((one) => one.startsWith("model."));
  const table = tables.find((one) => one.endsWith(".safetensors")) ?? tables[0];
  if (table === undefined) throw refuse(`${name} holds no table of tokens`);
  const home = path.join(to, `models--${name.replaceAll("/", "--")}`);
  const folder = path.join(home, "snapshots", known.sha);
  await mkdir(folder, { recursive: true });
  // The table comes last: without it, the model is not complete.
  for (const file of [...files.filter((one) => !tables.includes(one)), table]) {
    const target = path.join(folder, file);
    if (existsSync(target)) continue;
    const response = await read(`${HUB}/${name}/resolve/${known.sha}/${file}`);
    const draft = `${target}.${process.pid}.tmp`;
    try {
      await pipeline(Readable.fromWeb(response.body as never), createWriteStream(draft));
      await rename(draft, target);
    } finally {
      await rm(draft, { force: true });
    }
  }
  // Where the libraries of Hugging Face look for the last revision.
  await mkdir(path.join(home, "refs"), { recursive: true });
  await writeFile(path.join(home, "refs", "main"), known.sha);
  return folder;
}

function refuse(message: string, cause?: unknown): KnowledgeBaseError {
  return new KnowledgeBaseError("model", message, { cause });
}
