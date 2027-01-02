/**
 * Cuts the table of a static model in files that a page can read. For Node.
 *
 * The table is the matrix with one row for each token. It comes from
 * `model.safetensors`, or from `model.onnx`, whose first matrix it is.
 */
import { existsSync } from "node:fs";
import { type FileHandle, mkdir, open, readdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";

import {
  BYTES_PER_VALUE,
  LAYOUT_FILE,
  type ModelLayout,
  partName,
  TOKENIZER_FILES,
} from "./model-layout.ts";

const MEGABYTE = 1_000_000;
export const RANGE_PART = 20 * MEGABYTE;
const SMALL_PART = 64_000;
/** A page loads a table of this size at the start: it is one request. */
const WHOLE = 40 * MEGABYTE;

const CUT = "the file of the model is cut: get it again";

export interface ModelOptions {
  /** The identifier that the database records. */
  model: string;
  /** `range` for a host that answers partial requests, `files` for the others. */
  layout: "range" | "files";
  /** In bytes. A small model is no longer in one file when it is given. */
  maxFileSize?: number;
}

/** Where the table is in its file: `rows` rows of `dimensions` floats. */
export interface Table {
  start: number;
  rows: number;
  dimensions: number;
}

/** A model that can be written: nothing is left to refuse. */
export interface PreparedModel {
  layout: ModelLayout;
  write(output: string): Promise<void>;
}

export async function prepareModel(
  source: string,
  { model, layout, maxFileSize }: ModelOptions,
): Promise<PreparedModel> {
  const { name, table } = await findTable(source);
  const width = table.dimensions * BYTES_PER_VALUE;
  const whole = maxFileSize === undefined && table.rows * width <= WHOLE;
  const size = maxFileSize ?? (layout === "range" ? RANGE_PART : SMALL_PART);
  const rowsPerPart = whole ? table.rows : Math.floor(size / width);
  if (rowsPerPart < 1) {
    throw new Error(`a file of the model needs ${width} bytes or more`);
  }
  const description: ModelLayout = {
    model,
    dimensions: table.dimensions,
    rows: table.rows,
    rowsPerPart,
    access: whole ? "whole" : layout === "range" ? "range" : "part",
  };
  const texts = new Map([[LAYOUT_FILE, JSON.stringify(description)]]);
  for (const name of TOKENIZER_FILES) {
    // Written again without spaces: half of the size for some models.
    const content = JSON.parse(await readFile(path.join(source, name), "utf8"));
    texts.set(name, JSON.stringify(content));
  }
  return {
    layout: description,
    async write(output) {
      await mkdir(output, { recursive: true });
      const file = await open(path.join(source, name));
      try {
        for (let part = 0; part * rowsPerPart < table.rows; part++) {
          const first = part * rowsPerPart;
          const rows = Math.min(rowsPerPart, table.rows - first);
          const bytes = await read(file, table.start + first * width, rows * width);
          await writeFile(path.join(output, partName(part)), bytes);
        }
      } finally {
        await file.close();
      }
      for (const [name, text] of texts) await writeFile(path.join(output, name), text);
    },
  };
}

export async function writeModel(
  source: string,
  output: string,
  options: ModelOptions,
): Promise<ModelLayout> {
  const prepared = await prepareModel(source, options);
  await prepared.write(output);
  return prepared.layout;
}

/** The files that hold the table, the best one first. */
const TABLES = [
  ["model.safetensors", safetensorsTable],
  ["model.onnx", onnxTable],
] as const;

/**
 * The folder of a model among those that `duckdb-vectors fetch-models` writes,
 * from the identifier of the database: `fastembed:minishlab/potion-base-8M` is in
 * `models--minishlab--potion-base-8m-onnx/snapshots/<revision>`.
 */
export async function findModel(models: string, model: string): Promise<string> {
  const revisions = await findRevisions(models, model);
  for (const revision of revisions) {
    // A cache that is cleaned leaves links that lead nowhere.
    if (TABLES.some(([name]) => existsSync(path.join(revision, name)))) return revision;
  }
  if (revisions[0]) return revisions[0];
  throw new Error(
    `${models} does not hold ${model}: run "duckdb-vectors fetch-models" first`,
  );
}

/** The licence of a model, or its card, which gives it. `fetch-models` gets both. */
export async function findLicence(
  models: string,
  model: string,
): Promise<string | undefined> {
  const revisions = await findRevisions(models, model);
  for (const wanted of [/^licen[cs]e/i, /^readme\.md$/i]) {
    for (const revision of revisions) {
      const name = (await readdir(revision)).sort().find((one) => wanted.test(one));
      if (name) return readFile(path.join(revision, name), "utf8");
    }
  }
  return undefined;
}

async function findRevisions(models: string, model: string): Promise<string[]> {
  const name = model.slice(model.indexOf(":") + 1).replaceAll("/", "--").toLowerCase();
  const folders = await readdir(models);
  const revisions: string[] = [];
  for (const wanted of [`models--${name}-onnx`, `models--${name}`]) {
    const found = folders.find((one) => one.toLowerCase() === wanted);
    if (!found) continue;
    const snapshots = path.join(models, found, "snapshots");
    for (const revision of (await readdir(snapshots)).sort()) {
      revisions.push(path.join(snapshots, revision));
    }
  }
  return revisions;
}

/** The file of a model that holds its table, and where the table is in it. */
export async function findTable(source: string): Promise<{ name: string; table: Table }> {
  for (const [name, locate] of TABLES) {
    if (!existsSync(path.join(source, name))) continue;
    const file = await open(path.join(source, name));
    try {
      const table = await locate(file);
      if (!table) continue;
      const end = table.start + table.rows * table.dimensions * BYTES_PER_VALUE;
      if ((await file.stat()).size < end) throw new Error(CUT);
      return { name, table };
    } finally {
      await file.close();
    }
  }
  throw new Error(
    `${source} holds no table of tokens: the SDK runs static models, such as ` +
      "minishlab/potion-multilingual-128M",
  );
}

async function read(file: FileHandle, start: number, length: number): Promise<Buffer> {
  const bytes = Buffer.alloc(length);
  let done = 0;
  while (done < length) {
    const { bytesRead } = await file.read(bytes, done, length - done, start + done);
    if (bytesRead === 0) throw new Error(CUT);
    done += bytesRead;
  }
  return bytes;
}

async function safetensorsTable(file: FileHandle): Promise<Table | undefined> {
  const size = Number((await read(file, 0, 8)).readBigUInt64LE());
  const header = JSON.parse((await read(file, 8, size)).toString("utf8"));
  const names = Object.keys(header).filter((name) => name !== "__metadata__");
  const table = header["embeddings"];
  // A model with other tensors does more than a mean of rows.
  if (names.length !== 1 || table?.dtype !== "F32" || table.shape.length !== 2) {
    return undefined;
  }
  const [rows, dimensions] = table.shape;
  return { start: 8 + size + table.data_offsets[0], rows, dimensions };
}

// The few fields of the ONNX format, in protocol buffers, that lead to the table.
const MODEL_GRAPH = 7;
const GRAPH_INITIALIZER = 5;
const TENSOR_DIMS = 1;
const TENSOR_TYPE = 2;
const TENSOR_RAW_DATA = 9;
const FLOAT = 1;
const VARINT = 0;
const FIXED64 = 1;
const BYTES = 2;
const FIXED32 = 5;

interface Field {
  number: number;
  /** The value of a number, or the place of the bytes. */
  value: number;
  start: number;
  end: number;
  type: number;
}

async function onnxTable(file: FileHandle): Promise<Table | undefined> {
  const { size } = await file.stat();
  const matrices: Table[] = [];
  for await (const graph of fields(file, 0, size)) {
    if (graph.number !== MODEL_GRAPH) continue;
    for await (const tensor of fields(file, graph.start, graph.end)) {
      if (tensor.number !== GRAPH_INITIALIZER) continue;
      const table = await matrix(file, tensor);
      if (table) matrices.push(table);
    }
  }
  // A model with several matrices does more than a mean of rows.
  return matrices.length === 1 ? matrices[0] : undefined;
}

async function matrix(file: FileHandle, tensor: Field): Promise<Table | undefined> {
  const dims: number[] = [];
  let type = 0;
  let data: Field | undefined;
  for await (const field of fields(file, tensor.start, tensor.end)) {
    if (field.number === TENSOR_DIMS && field.type === VARINT) dims.push(field.value);
    else if (field.number === TENSOR_DIMS) {
      const packed = await read(file, field.start, field.end - field.start);
      for (let at = 0; at < packed.length; ) {
        const [value, length] = varint(packed, at);
        dims.push(value);
        at += length;
      }
    } else if (field.number === TENSOR_TYPE) type = field.value;
    else if (field.number === TENSOR_RAW_DATA) data = field;
  }
  const [rows, dimensions] = dims;
  if (type !== FLOAT || dims.length !== 2 || !data || !rows || !dimensions) {
    return undefined;
  }
  if (data.end - data.start !== rows * dimensions * BYTES_PER_VALUE) return undefined;
  return { start: data.start, rows, dimensions };
}

/** The fields of a message, without reading the large ones. */
async function* fields(file: FileHandle, from: number, end: number): AsyncGenerator<Field> {
  const headerSize = 20; // Two numbers of 10 bytes at most.
  for (let at = from; at < end; ) {
    const head = await read(file, at, Math.min(headerSize, end - at));
    const [key, keyLength] = varint(head, 0);
    const [number, type] = [Math.floor(key / 8), key % 8];
    let start = at + keyLength;
    let value = 0;
    let length: number;
    if (type === VARINT) [value, length] = varint(head, keyLength);
    else if (type === BYTES) {
      const [size, sizeLength] = varint(head, keyLength);
      start += sizeLength;
      length = size;
    } else if (type === FIXED64) length = 8;
    else if (type === FIXED32) length = 4;
    else throw new Error("the ONNX file of the model cannot be read");
    yield { number, type, value, start, end: start + length };
    at = start + length;
  }
}

/** A number and the count of its bytes. */
function varint(bytes: Uint8Array, at: number): [number, number] {
  let value = 0;
  for (let i = 0; at + i < bytes.length; i++) {
    const byte = bytes[at + i]!;
    value += (byte & 0x7f) * 2 ** (7 * i);
    if (byte < 0x80) return [value, i + 1];
  }
  throw new Error("the ONNX file of the model cannot be read");
}
