/** A static model: the vector of a text is the mean of the rows of its tokens. */
import { Tokenizer } from "@huggingface/tokenizers";

import { KnowledgeBaseError } from "./errors.ts";
import {
  BYTES_PER_VALUE,
  LAYOUT_FILE,
  type ModelLayout,
  partName,
  TOKENIZER_FILES,
} from "./model-layout.ts";
import type { Embedder } from "./types.ts";

/** The model reads this number of tokens. The rest of a question is not seen. */
const WINDOW = 512;

interface TokenizerFile {
  model: {
    unk_id?: number;
    unk_token?: string;
    vocab: Record<string, number> | [string, number][];
  };
}

/** Reads a file of the site, or a part of it. */
export type Fetch = (url: string, init?: RequestInit) => Promise<Response>;

export async function download(
  url: string,
  init?: RequestInit,
  get: Fetch = fetch,
): Promise<Response> {
  let response: Response;
  try {
    response = await get(url, init);
  } catch (error) {
    throw new KnowledgeBaseError("start", `${url} cannot be read: ${error}`);
  }
  if (!response.ok) {
    throw new KnowledgeBaseError("start", `${url} answered ${response.status}`);
  }
  return response;
}

async function readJson(url: string, get: Fetch): Promise<any> {
  const response = await download(url, undefined, get);
  try {
    return await response.json();
  } catch (cause) {
    throw new KnowledgeBaseError(
      "start",
      `${url} is not the file expected: check the address of the model`,
      { cause },
    );
  }
}

export class StaticEmbedder implements Embedder {
  readonly model: string;
  readonly dimensions: number;
  readonly #base: string;
  readonly #layout: ModelLayout;
  readonly #tokenizer: Tokenizer;
  readonly #unknown: number;
  readonly #get: Fetch;
  readonly #rows = new Map<number, Promise<Float32Array>>();
  readonly #parts = new Map<number, Promise<ArrayBuffer>>();

  private constructor(
    base: string,
    layout: ModelLayout,
    file: TokenizerFile,
    config: object,
    get: Fetch,
  ) {
    this.model = layout.model;
    this.dimensions = layout.dimensions;
    this.#base = base;
    this.#layout = layout;
    this.#tokenizer = new Tokenizer(file, config);
    this.#unknown = unknownToken(file);
    this.#get = get;
  }

  /** Reads the tokenizer, and the table too when it is small. */
  static async open(address: string, get: Fetch = fetch): Promise<StaticEmbedder> {
    const base = address.endsWith("/") ? address : `${address}/`;
    const [layout, file, config] = await Promise.all(
      [LAYOUT_FILE, ...TOKENIZER_FILES].map((name) => readJson(base + name, get)),
    );
    const embedder = new StaticEmbedder(base, layout, file, config, get);
    if (layout.access === "whole") await embedder.#part(0);
    return embedder;
  }

  async embed(text: string): Promise<number[]> {
    const ids = this.#tokenizer.encode(text, { add_special_tokens: false }).ids;
    // The model cuts the text first, then ignores the tokens it does not know.
    const known = ids.slice(0, WINDOW).filter((id) => id !== this.#unknown);
    const rows = await Promise.all(known.map((id) => this.#row(id)));
    const sum = new Array<number>(this.dimensions).fill(0);
    for (const row of rows) {
      for (let i = 0; i < sum.length; i++) sum[i]! += row[i]!;
    }
    const norm = Math.hypot(...sum) || 1;
    return sum.map((value) => value / norm);
  }

  #row(id: number): Promise<Float32Array> {
    return remember(this.#rows, id, () => this.#read(id));
  }

  #part(part: number): Promise<ArrayBuffer> {
    return remember(this.#parts, part, async () =>
      (await download(this.#base + partName(part), undefined, this.#get)).arrayBuffer(),
    );
  }

  async #read(id: number): Promise<Float32Array> {
    const { rowsPerPart, access } = this.#layout;
    const part = Math.floor(id / rowsPerPart);
    const width = this.dimensions * BYTES_PER_VALUE;
    const start = (id % rowsPerPart) * width;
    if (access !== "range") {
      return new Float32Array(await this.#part(part), start, this.dimensions);
    }
    const url = this.#base + partName(part);
    const headers = { Range: `bytes=${start}-${start + width - 1}` };
    const response = await download(url, { headers }, this.#get);
    if (response.status !== 206) {
      await response.body?.cancel();
      throw new KnowledgeBaseError(
        "start",
        `${url}: this host does not answer partial requests. Prepare the site ` +
          "again with --layout files",
      );
    }
    return new Float32Array(await response.arrayBuffer());
  }
}

/** One download for each key, and a new one after a failure. */
function remember<T>(
  known: Map<number, Promise<T>>,
  key: number,
  load: () => Promise<T>,
): Promise<T> {
  let found = known.get(key);
  if (!found) {
    found = load();
    known.set(key, found);
    found.catch(() => known.delete(key));
  }
  return found;
}

function unknownToken({ model }: TokenizerFile): number {
  if (model.unk_id !== undefined && model.unk_id !== null) return model.unk_id;
  if (Array.isArray(model.vocab) || !model.unk_token) return -1;
  return model.vocab[model.unk_token] ?? -1;
}
