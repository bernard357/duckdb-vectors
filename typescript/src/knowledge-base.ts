/** The queries of a knowledge base: they give the answers of the Python package. */
import type { Database, Row } from "./engine.ts";
import { fragmentOf, slugRegistry } from "./fragments.ts";
import type { Chunk, Embedder, SearchHit, SearchOptions } from "./types.ts";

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

/** Reciprocal rank fusion. The sort is stable: a tie keeps the order by meaning. */
function fuse(...rankings: string[][]): [string, number][] {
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
