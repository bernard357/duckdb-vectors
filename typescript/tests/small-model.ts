/** A model of a few rows, in the two formats that `fetch-models` can write. */
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";

export const WORDS = ["[PAD]", "[UNK]", "backup", "keys", "night", "page"];
export const DIMENSIONS = 4;
export const TABLE = Float32Array.from(
  WORDS.flatMap((_, row) => [row, row === 2 ? 3 : 0, 1, -row]),
);

const TOKENIZER = {
  version: "1.0",
  truncation: null,
  padding: null,
  added_tokens: [],
  normalizer: { type: "Lowercase" },
  pre_tokenizer: { type: "Whitespace" },
  post_processor: null,
  decoder: null,
  model: {
    type: "WordLevel",
    vocab: Object.fromEntries(WORDS.map((word, id) => [word, id])),
    unk_token: "[UNK]",
  },
};

const raw = Buffer.from(TABLE.buffer);
const SHAPE = [WORDS.length, DIMENSIONS];

/** With another width, the rows are those of the table, repeated. */
export function safetensors(tensors = 1, dimensions = DIMENSIONS): Buffer {
  const rows = WORDS.map((_, row) => {
    const bytes = raw.subarray(row * DIMENSIONS * 4, (row + 1) * DIMENSIONS * 4);
    return Buffer.alloc(dimensions * 4, bytes);
  });
  const table = Buffer.concat(rows);
  const shape = [WORDS.length, dimensions];
  const entry = { dtype: "F32", shape, data_offsets: [0, table.length] };
  const names = ["embeddings", "more"].slice(0, tensors);
  const header = Buffer.from(
    JSON.stringify(Object.fromEntries(names.map((name) => [name, entry]))),
  );
  const size = Buffer.alloc(8);
  size.writeBigUInt64LE(BigInt(header.length));
  return Buffer.concat([size, header, table]);
}

function number(value: number): number[] {
  return value < 128 ? [value] : [(value % 128) + 128, ...number(value >> 7)];
}

function message(field: number, content: Buffer): Buffer {
  return Buffer.concat([
    Buffer.from([field * 8 + 2, ...number(content.length)]),
    content,
  ]);
}

export function onnx(matrices = 1): Buffer {
  const scalar = message(5, Buffer.from([2 * 8, 7])); // Another tensor, not a matrix.
  const tensor = message(
    5,
    Buffer.concat([
      message(1, Buffer.from(SHAPE.flatMap(number))),
      Buffer.from([2 * 8, 1]),
      message(8, Buffer.from("embeddings")),
      message(9, raw),
    ]),
  );
  const graph = [message(2, Buffer.from("graph")), scalar];
  for (let i = 0; i < matrices; i++) graph.push(tensor);
  return Buffer.concat([Buffer.from([1 * 8, 8]), message(7, Buffer.concat(graph))]);
}

export async function writeSource(folder: string, files: Record<string, Buffer>) {
  await mkdir(folder, { recursive: true });
  const all = {
    ...files,
    "tokenizer.json": JSON.stringify(TOKENIZER, null, 2),
    "tokenizer_config.json": JSON.stringify({ unk_token: "[UNK]" }),
  };
  for (const [name, content] of Object.entries(all)) {
    await writeFile(path.join(folder, name), content);
  }
}
