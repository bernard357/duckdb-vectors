/**
 * Public interface of the TypeScript SDK (#175). Declarations only, no code.
 *
 * It follows the sketch of #173, and adds `attributes` and the code `newer`.
 */

// ---------------------------------------------------------------- Opening

/** Opens a file built by the Python package. It is never written. */
export declare function openKnowledgeBase(
  options: OpenOptions,
): Promise<KnowledgeBase>;

export interface OpenOptions {
  /** Address of the DuckDB file, or its bytes, which are copied. */
  database: string | Uint8Array;
  /** Address of the folder of the model that built the file, or an embedder. */
  model: string | Embedder;
  /** Address of the folder that holds DuckDB-Wasm. */
  engine: string;
  /** Address of the worker of the SDK. */
  worker: string;
  /** Milliseconds before `open` fails with the code `start` (60,000 by default). */
  timeout?: number;
}

/** Embeds the question in the application, in the page, for another model. */
export interface Embedder {
  /** The identifier that the file records, or the file is refused. */
  readonly model: string;
  readonly dimensions: number;
  embed(text: string): Promise<number[]>;
}

// ---------------------------------------------------------------- Reading

export interface KnowledgeBase {
  /** Hybrid search, in the order of the Python package. */
  search(text: string, options?: SearchOptions): Promise<SearchHit[]>;
  /** The text of a document, from a passage, a document or a line on. */
  read(reference: string, options?: ReadOptions): Promise<DocumentText>;
  documents(): Promise<DocumentEntry[]>;
  /** What a filter accepts, built-in fields included. */
  attributes(): Promise<Attribute[]>;
  /** Ends the running calls with the code `closed`. */
  close(): void;
}

export interface SearchOptions {
  /** 20 by default, as in Python. */
  topK?: number;
  /** The filters of the MCP tools: attributes, and the built-in fields. */
  filter?: Filter;
  /** False to rank with the vectors only. */
  hybrid?: boolean;
}

export type Scalar = string | number | boolean;
export type Filter = Record<string, Scalar | Constraint>;

export interface Constraint {
  eq?: Scalar;
  ne?: Scalar;
  in?: Scalar[];
  nin?: Scalar[];
  all?: Scalar[];
  gt?: string | number;
  gte?: string | number;
  lt?: string | number;
  lte?: string | number;
  prefix?: string;
  contains?: string;
  /** A regular expression of DuckDB, found anywhere in the text. */
  matches?: string;
  exists?: boolean;
  type?: string;
  /** A concept of the SKOS scheme and the narrower ones. */
  under?: string;
  caseInsensitive?: boolean;
}

export interface SearchHit {
  /** What to cite, and what to give to `read`: `backups-md#3`. */
  fragment: string;
  score: number;
  vectorRank: number | null;
  textRank: number | null;
  chunk: Chunk;
}

export interface Chunk {
  chunkId: string;
  text: string;
  title: string;
  locator: string;
  position: number;
  metadata: Record<string, unknown>;
}

export interface ReadOptions {
  fromLine?: number;
  maxLines?: number;
  /** 64 KB by default, 1 MB at most, as in Python. */
  maxBytes?: number;
  lineNumbers?: boolean;
}

export interface DocumentText {
  locator: string;
  slug: string;
  fragment: string;
  text: string;
  totalLines: number;
  linesReturned: number;
  /** Where to go on when `truncated` is true. */
  nextFromLine: number;
  truncated: boolean;
  truncationReason: "" | "max_lines" | "max_bytes";
}

export interface Attribute {
  /** Works in a filter as it is: `audience`, or `$.title` beside `title`. */
  name: string;
  /** `time` is for `indexed_at` only. */
  types: ("string" | "date" | "number" | "boolean" | "time")[];
  list: boolean;
}

export interface DocumentEntry {
  locator: string;
  slug: string;
}

// ---------------------------------------------------------------- Errors

export type ErrorCode =
  // The file cannot be used: build it again with the Python package.
  | "empty"
  | "schema"
  | "dimensions"
  | "model"
  | "keyword-index"
  // A newer release built the file: upgrade the SDK.
  | "newer"
  // The call is wrong: the message tells an agent how to correct it.
  | "filter"
  | "reference"
  // The site or the application is wrong.
  | "start"
  | "closed"
  // In Node: the manifest, the DuckDB extension or the files must be repaired.
  | "manifest"
  | "extension"
  | "read-only"
  // In Node: another program has the knowledge base. Try again.
  | "busy"
  // In Node: the memory refuses the call, and nothing is written.
  | "no-memory"
  | "outside"
  | "invalid"
  | "unknown-note"
  | "ambiguous";

export declare class KnowledgeBaseError extends Error {
  readonly code: ErrorCode;
}

// ---------------------------------------------------------------- Examples

/** An agent in a web page: four functions, and a load at the first call. */
export function agentFunctions(files: OpenOptions) {
  let opened: Promise<KnowledgeBase> | undefined;
  const open = () =>
    (opened ??= openKnowledgeBase(files).catch((error) => {
      opened = undefined; // A failed download can be tried again.
      throw error;
    }));
  /** The agent can correct a wrong filter, not a broken file. */
  const answer = async <T>(work: (kb: KnowledgeBase) => Promise<T>) => {
    try {
      return await work(await open());
    } catch (error) {
      const correctable =
        error instanceof KnowledgeBaseError &&
        (error.code === "filter" || error.code === "reference");
      if (correctable) return { error: error.message };
      throw error;
    }
  };
  return {
    search: (text: string, limit = 8, filter?: Filter) =>
      answer(async (kb) =>
        (await kb.search(text, { topK: limit, filter })).map((hit) => ({
          reference: hit.fragment,
          title: hit.chunk.title,
          text: hit.chunk.text,
          metadata: hit.chunk.metadata,
        })),
      ),
    read: (reference: string, fromLine?: number, maxLines = 80) =>
      answer((kb) => kb.read(reference, { fromLine, maxLines })),
    documents: () => answer((kb) => kb.documents()),
    attributes: () => answer((kb) => kb.attributes()),
  };
}

/** A desktop application: its own files, and a database that is replaced. */
export async function openLibrary(
  readDatabase: () => Promise<Uint8Array>,
  askToRebuild: (reason: string) => void,
): Promise<KnowledgeBase | undefined> {
  try {
    return await openKnowledgeBase({
      database: await readDatabase(),
      model: "app://models/multilingual/",
      engine: "app://duckdb/",
      worker: "app://duckdb-vectors/worker.js",
    });
  } catch (error) {
    if (error instanceof KnowledgeBaseError && error.code === "schema") {
      askToRebuild(error.message);
      return undefined;
    }
    throw error;
  }
}
