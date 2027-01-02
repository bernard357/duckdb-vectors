/** The queries of a knowledge base: they give the answers of the Python package. */
import { type Database, type Row, unreadable } from "./engine.ts";
import { type ErrorCode, KnowledgeBaseError } from "./errors.ts";
import {
  bare,
  type Clause,
  compileFilter,
  conceptIris,
  FIELDS,
  hasExpression,
  hidden,
  isName,
  refusedExpression,
  type Vocabulary,
} from "./filters.ts";
import {
  fragmentOf,
  type Reference,
  resolveReference,
  slugRegistry,
  startLines,
  wrong,
} from "./fragments.ts";
import { splitLines, takeLines } from "./reading.ts";
import type {
  Attribute,
  Chunk,
  DocumentEntry,
  DocumentText,
  Embedder,
  Filter,
  ReadOptions,
  Scalar,
  SearchHit,
  SearchOptions,
} from "./types.ts";

const RRF_K = 60;
const TOP_K = 20;
/** Each ranking is deeper than the answer, so that both can agree on a passage. */
const DEPTH = 4;
/** The newest schema of the Python package that this SDK can read. */
const SCHEMA_VERSION = 2;
const NEEDED = ["chunks.locator", "index_state.key", "chunk_attributes.path"];

export class KnowledgeBase {
  readonly #database: Database;
  readonly #embedder: Embedder;
  readonly #slugs: Map<string, string>;
  /** How the locators of the notes start, when the file has a memory. */
  readonly #memory: string | undefined;
  #vocabulary: Promise<Vocabulary> | undefined;

  private constructor(
    database: Database,
    embedder: Embedder,
    slugs: Map<string, string>,
    memory: string | undefined,
  ) {
    this.#database = database;
    this.#embedder = embedder;
    this.#slugs = slugs;
    this.#memory = memory;
  }

  /** Checks that the SDK can read the file, and that the model built it. */
  static async open(database: Database, embedder: Embedder): Promise<KnowledgeBase> {
    let slugs: Map<string, string>;
    let origin: Origin;
    try {
      origin = await inspect(database);
      match(origin, embedder);
      slugs = await readSlugs(database);
    } catch (error) {
      // DuckDB attaches a file that was cut, and fails when it reads a table.
      throw error instanceof KnowledgeBaseError ? error : unreadable(error);
    }
    return new KnowledgeBase(database, embedder, slugs, origin.memory);
  }

  /** The passages closest to a vector, by meaning. */
  async vectorRanking(
    embedding: readonly number[],
    limit: number,
    filter?: Filter,
  ): Promise<string[]> {
    const { text: where, params } = await this.#where(filter);
    return this.#ids(
      filter,
      `SELECT chunk_id FROM chunks WHERE ${where}
       ORDER BY array_cosine_distance(embedding, ${vector(embedding)}), chunk_id
       LIMIT ${Math.trunc(limit)}`,
      params,
    );
  }

  /** The passages with the words of a text. Scores are rounded as in Python. */
  async textRanking(text: string, limit: number, filter?: Filter): Promise<string[]> {
    const { text: where, params } = await this.#where(filter);
    return this.#ids(
      filter,
      `SELECT chunk_id FROM (
         SELECT chunk_id, fts_main_chunks.match_bm25(chunk_id, ?) AS score
         FROM chunks WHERE ${where}
       ) WHERE score IS NOT NULL
       ORDER BY round(score, 10) DESC, chunk_id
       LIMIT ${Math.trunc(limit)}`,
      [text, ...params],
    );
  }

  /** Without a filter, every passage except the notes that others replace. */
  async #where(filter: Filter | undefined): Promise<Clause> {
    const shown = this.#current(filter);
    if (filter === undefined) return shown;
    this.#vocabulary ??= readVocabulary(this.#database);
    this.#vocabulary.catch(() => (this.#vocabulary = undefined));
    const { text, params } = compileFilter(filter, await this.#vocabulary);
    return { text: `${shown.text} AND (${text})`, params: [...shown.params, ...params] };
  }

  /** A note that is superseded or retired comes back when a filter asks for it. */
  #current(filter: Filter | undefined): Clause {
    const asked = Object.keys(filter ?? {}).some((name) => bare(name) === "memory.status");
    if (this.#memory === undefined || asked) return { text: "true", params: [] };
    // By the attributes: the JSON functions would be one more download in a page.
    return {
      text: `NOT (starts_with(locator, ?::VARCHAR) AND chunk_id IN (
        SELECT chunk_id FROM chunk_attributes
        WHERE path = '$.memory.status' AND value IN ('superseded', 'retired')))`,
      params: [this.#memory],
    };
  }

  async #ids(
    filter: Filter | undefined,
    sql: string,
    params: Scalar[],
  ): Promise<string[]> {
    try {
      const rows = await this.#database.query(sql, params);
      return rows.map((row) => String(row["chunk_id"]));
    } catch (error) {
      throw (hasExpression(filter) && refusedExpression(error)) || error;
    }
  }

  async search(
    text: string,
    { topK = TOP_K, hybrid = true, filter }: SearchOptions = {},
    /** The vector of the text, when the application has computed it. */
    given?: readonly number[],
  ): Promise<SearchHit[]> {
    if (!(Number.isInteger(topK) && topK >= 0)) {
      throw new KnowledgeBaseError(
        "filter",
        `topK must be a whole number from 0, not ${topK}`,
      );
    }
    const depth = topK * DEPTH;
    const embedding = given ?? (await this.#embedder.embed(text));
    const byVector = await this.vectorRanking(embedding, depth, filter);
    const byText = hybrid ? await this.textRanking(text, depth, filter) : [];
    const best = fuse(byVector, byText).slice(0, topK);
    const passages = await this.#passages(best.map(([id]) => id));
    return best.map(([id, score]) => {
      const { chunk, number } = passages.get(id)!;
      return {
        fragment: fragmentOf(this.#slugs.get(chunk.locator)!, number),
        score,
        vectorRank: rank(byVector, id),
        textRank: rank(byText, id),
        chunk,
      };
    });
  }

  /** Every document once, in the order of the locators. */
  documents(): DocumentEntry[] {
    return [...this.#slugs].map(([locator, slug]) => ({ locator, slug }));
  }

  /** What a filter accepts: the built-in fields, then the attributes by name. */
  async attributes(): Promise<Attribute[]> {
    const listed = new Map<string, Attribute>();
    for (const [name, { kind }] of FIELDS) {
      const type = kind === "text" ? "string" : kind;
      listed.set(name, { name, types: [type], list: false });
    }
    const rows = await this.#database.query(
      `SELECT DISTINCT path, type, regexp_replace(path, '\\[\\*\\]$', '') AS name
       FROM chunk_attributes ORDER BY name, type`,
    );
    for (const row of rows) {
      const [path, type] = [String(row["path"]), row["type"] as Attribute["types"][0]];
      if (!isName(path)) continue;
      // A built-in field owns the bare name.
      const name = hidden(bare(path)) ? `$.${bare(path)}` : bare(path);
      const found = listed.get(name) ?? { name, types: [], list: false };
      if (!found.types.includes(type)) found.types.push(type);
      found.list ||= path.endsWith("[*]");
      listed.set(name, found);
    }
    return [...listed.values()];
  }

  async read(
    reference: string,
    { fromLine, maxLines, maxBytes, lineNumbers = true }: ReadOptions = {},
  ): Promise<DocumentText> {
    for (const [name, value] of Object.entries({ fromLine, maxLines, maxBytes })) {
      if (value !== undefined && !(Number.isInteger(value) && value >= 1)) {
        throw wrong(`${name} must be a whole number from 1, not ${value}`);
      }
    }
    const found = resolveReference(reference, this.#slugs);
    const slug = this.#slugs.get(found.locator)!;
    const passages = await this.#database.query(
      `SELECT chunk_id, text FROM chunks
       WHERE locator = ? ORDER BY position, chunk_id`,
      [found.locator],
    );
    let number = passageNumber(found, slug, passages);
    // The file holds the passages only: the document is made of them.
    const texts = passages.map((row) => String(row["text"]));
    const text = texts.join("\n");
    let first = fromLine ?? 1;
    if (fromLine !== undefined || number > 1) {
      const starts = startLines(text, texts);
      if (fromLine === undefined) first = starts[number - 1]!;
      // The last passage that starts at this line or before.
      else number = Math.max(1, starts.filter((line) => line <= fromLine).length);
    }
    const lines = splitLines(text);
    const available = lines.slice(first - 1);
    const { taken, reason } = takeLines(available, { maxLines, maxBytes });
    const truncated = taken.length < available.length;
    return {
      locator: found.locator,
      slug,
      fragment: fragmentOf(slug, number),
      text: taken
        .map((line, i) =>
          lineNumbers ? `${String(first + i).padStart(6)}  ${line}` : line,
        )
        .join("\n"),
      totalLines: lines.length,
      linesReturned: taken.length,
      nextFromLine: truncated ? first + taken.length : lines.length,
      truncated,
      truncationReason: truncated ? reason : "",
    };
  }

  /** Passages by id, each with its number in its document. */
  async #passages(ids: string[]): Promise<Map<string, { chunk: Chunk; number: number }>> {
    if (ids.length === 0) return new Map();
    const marks = ids.map(() => "?").join(", ");
    const rows = await this.#database.query(
      `WITH numbered AS (
         SELECT chunk_id, row_number() OVER (
           PARTITION BY locator ORDER BY position, chunk_id
         )::INTEGER AS number
         FROM chunks
         WHERE locator IN (SELECT locator FROM chunks WHERE chunk_id IN (${marks}))
       )
       SELECT chunk_id, text, title, locator, position::INTEGER AS position,
              metadata::VARCHAR AS metadata, number
       FROM chunks JOIN numbered USING (chunk_id)
       WHERE chunk_id IN (${marks})`,
      [...ids, ...ids],
    );
    return new Map(
      rows.map((row) => [
        String(row["chunk_id"]),
        { chunk: toChunk(row), number: Number(row["number"]) },
      ]),
    );
  }
}

/** The slug of each document, in the order of the locators. */
export async function readSlugs(database: Database): Promise<Map<string, string>> {
  const rows = await database.query(
    // By DuckDB: a browser only computes a hash on a page in https.
    `SELECT locator, sha256(locator) AS hash
     FROM (SELECT DISTINCT locator FROM chunks) ORDER BY locator`,
  );
  return slugRegistry(
    new Map(rows.map((row) => [String(row["locator"]), String(row["hash"])])),
  );
}

/** The attributes and the concepts of a file, to compile its filters. */
export async function readVocabulary(database: Database): Promise<Vocabulary> {
  const paths = await database.query("SELECT DISTINCT path FROM chunk_attributes");
  const vocabulary = { paths: new Set(paths.map((row) => String(row["path"]))) };
  // An older release did not record the prefixes: `under` is then refused.
  const [prefixes] = await database.query(
    `SELECT value FROM index_state WHERE key = 'graph_prefixes' AND EXISTS (
       SELECT * FROM duckdb_tables()
       WHERE database_name = current_database() AND table_name = 'concepts')`,
  );
  if (!prefixes) return vocabulary;
  const iris = await database.query("SELECT iri FROM concepts ORDER BY iri");
  const concepts = conceptIris(
    JSON.parse(String(prefixes["value"])),
    iris.map((row) => String(row["iri"])),
  );
  return { ...vocabulary, concepts };
}

/** What built a file: a model, when it is recorded, and the width of its vectors. */
export interface Origin {
  model: string;
  dimensions: number;
  /** How the locators of the notes start, such as `file://memory/`. */
  memory: string | undefined;
}

function refuse(code: ErrorCode, reason: string): KnowledgeBaseError {
  return new KnowledgeBaseError(
    code,
    `${reason}${reason.endsWith("or") ? " " : ": "}build it again with the ` +
      "duckdb-vectors Python package",
  );
}

/** What a file has: the type of each column, and the values of `index_state`. */
export interface Contents {
  columns: Map<string, string>;
  state: Map<string, string>;
}

/** Refuses a file without our tables, or with those of another release. */
export async function examine(database: Database): Promise<Contents> {
  // The engine lists the tables of every attached file: keep those of this one.
  const columns = new Map(
    (
      await database.query(
        `SELECT table_name || '.' || column_name AS name, data_type AS type
         FROM duckdb_columns()
         WHERE database_name = current_database() AND schema_name = 'main'`,
      )
    ).map((row) => [String(row["name"]), String(row["type"])]),
  );
  const state = new Map<string, string>();
  if (columns.has("index_state.key")) {
    for (const row of await database.query("SELECT key, value FROM index_state")) {
      state.set(String(row["key"]), String(row["value"]));
    }
  }

  // The version first: a newer release can have renamed what follows. A file has
  // none when it was built before the version was recorded.
  const version = state.get("schema_version");
  if (version !== undefined) {
    if (!/^\d+$/.test(version) || Number(version) > SCHEMA_VERSION) {
      throw new KnowledgeBaseError(
        "newer",
        `The database has the schema version ${version}, and this SDK reads up to ` +
          `${SCHEMA_VERSION}: upgrade the SDK`,
      );
    }
  }
  if (!columns.has("chunks.chunk_id")) {
    throw refuse("empty", "The database holds no index");
  }
  const missing = NEEDED.filter((name) => !columns.has(name));
  if (missing.length > 0) {
    throw refuse("schema", `An older release built the database (no ${missing[0]})`);
  }
  return { columns, state };
}

/** Whether the words of the last changes are not in the keyword index yet. */
export async function keywordsAreLate(
  database: Database,
  state: Contents["state"],
): Promise<boolean> {
  const [index] = await database.query(
    `SELECT count(*)::INTEGER AS n FROM duckdb_tables()
     WHERE database_name = current_database()
       AND schema_name = 'fts_main_chunks' AND table_name = 'docs'`,
  );
  return state.get("keyword_index") === "stale" || !index?.["n"];
}

/** Refuses a file that would give wrong answers, or none, with what to do. */
export async function inspect(database: Database): Promise<Origin> {
  const contents = await examine(database);
  const [row] = await database.query("SELECT count(*)::INTEGER AS n FROM chunks");
  if (!row?.["n"]) throw refuse("empty", "The index of the database is empty");
  if (await keywordsAreLate(database, contents.state)) {
    throw refuse("keyword-index", "The keyword index of the database is out of date");
  }
  return originOf(contents);
}

export function originOf({ columns, state }: Contents): Origin {
  const width = /\[(\d+)\]/.exec(columns.get("chunks.embedding") ?? "")?.[1];
  return {
    model: modelOf(state.get("embedding_model")),
    dimensions: Number(width),
    memory: state.get("memory_prefix"),
  };
}

/** Refuses another model than the one that built the file. */
function match({ model: built, dimensions: width }: Origin, embedder: Embedder): void {
  if (width !== embedder.dimensions) {
    throw refuse(
      "dimensions",
      `The vectors of the database have ${width} dimensions${built && `, from ${built}`}, ` +
        `and those of the model ${embedder.model} have ${embedder.dimensions}. Give ` +
        "the model that built the database, or",
    );
  }
  if (built && built !== embedder.model) {
    throw refuse(
      "model",
      `${built} built the database, and the model given is ${embedder.model}. Give ` +
        "the model that built the database, or",
    );
  }
}

/** The model that a file records. An older file has no record, or another form. */
function modelOf(record: string | undefined): string {
  try {
    const { model } = JSON.parse(record ?? "{}");
    return typeof model === "string" ? model : "";
  } catch {
    return "";
  }
}

/** The number of the passage where a reading starts, from 1. */
function passageNumber(
  { locator, chunkId, number = 1 }: Reference,
  slug: string,
  passages: Row[],
): number {
  const found =
    chunkId === undefined
      ? number
      : passages.findIndex((row) => row["chunk_id"] === chunkId) + 1;
  if (found >= 1 && found <= passages.length) return found;
  const name = chunkId ?? fragmentOf(slug, number);
  throw wrong(
    `There is no passage "${name}": ${locator} has ${passages.length} passages, ` +
      `and their numbers start at 1, as in ${fragmentOf(slug, 1)}`,
  );
}

/** Reciprocal rank fusion. The sort is stable: a tie keeps the order by meaning. */
export function fuse(...rankings: string[][]): [string, number][] {
  const scores = new Map<string, number>();
  for (const ranking of rankings) {
    ranking.forEach((id, index) => {
      scores.set(id, (scores.get(id) ?? 0) + 1 / (RRF_K + index + 1));
    });
  }
  return [...scores].sort((a, b) => b[1] - a[1]);
}

function rank(ranking: string[], id: string): number | null {
  const index = ranking.indexOf(id);
  return index < 0 ? null : index + 1;
}

/** A vector as SQL. `Number` makes sure that nothing else gets in the query. */
export function vector(values: readonly number[]): string {
  return `[${values.map(Number).join(",")}]::FLOAT[${values.length}]`;
}

function toChunk(row: Row): Chunk {
  return {
    chunkId: String(row["chunk_id"]),
    text: String(row["text"]),
    title: String(row["title"] ?? ""),
    locator: String(row["locator"]),
    position: Number(row["position"]),
    metadata: JSON.parse(String(row["metadata"] ?? "{}")),
  };
}
