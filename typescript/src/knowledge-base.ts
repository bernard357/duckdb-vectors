/** The queries of a knowledge base: they give the answers of the Python package. */
import type { Database, Row } from "./engine.ts";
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
  Chunk,
  DocumentEntry,
  DocumentText,
  Embedder,
  ReadOptions,
  SearchHit,
  SearchOptions,
} from "./types.ts";

const RRF_K = 60;
const TOP_K = 20;
/** Each ranking is deeper than the answer, so that both can agree on a passage. */
const DEPTH = 4;

export class KnowledgeBase {
  readonly #database: Database;
  readonly #embedder: Embedder;
  readonly #slugs: Map<string, string>;

  private constructor(
    database: Database,
    embedder: Embedder,
    slugs: Map<string, string>,
  ) {
    this.#database = database;
    this.#embedder = embedder;
    this.#slugs = slugs;
  }

  static async open(database: Database, embedder: Embedder): Promise<KnowledgeBase> {
    const rows = await database.query(
      "SELECT DISTINCT locator FROM chunks ORDER BY locator",
    );
    const slugs = await slugRegistry(rows.map((row) => String(row["locator"])));
    return new KnowledgeBase(database, embedder, slugs);
  }

  /** The passages closest to a vector, by meaning. */
  vectorRanking(embedding: readonly number[], limit: number): Promise<string[]> {
    return this.#ids(
      `SELECT chunk_id FROM chunks
       ORDER BY array_cosine_distance(embedding, ${vector(embedding)}), chunk_id
       LIMIT ${Math.trunc(limit)}`,
    );
  }

  /** The passages with the words of a text. Scores are rounded as in Python. */
  textRanking(text: string, limit: number): Promise<string[]> {
    return this.#ids(
      `SELECT chunk_id FROM (
         SELECT chunk_id, fts_main_chunks.match_bm25(chunk_id, ?) AS score FROM chunks
       ) WHERE score IS NOT NULL
       ORDER BY round(score, 10) DESC, chunk_id
       LIMIT ${Math.trunc(limit)}`,
      [text],
    );
  }

  async #ids(sql: string, params?: string[]): Promise<string[]> {
    const rows = await this.#database.query(sql, params);
    return rows.map((row) => String(row["chunk_id"]));
  }

  async search(
    text: string,
    { topK = TOP_K, hybrid = true }: Omit<SearchOptions, "filter"> = {},
  ): Promise<SearchHit[]> {
    const depth = topK * DEPTH;
    const embedding = await this.#embedder.embed(text);
    const byVector = await this.vectorRanking(embedding, depth);
    const byText = hybrid ? await this.textRanking(text, depth) : [];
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
