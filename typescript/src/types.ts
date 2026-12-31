/** The public types, as in specs/175-typescript-sdk/contracts/sdk-api.ts. */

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
