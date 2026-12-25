/** Replays a corpus of the conformance set, in Node or in the worker of a page. */
import type { Database } from "../src/engine.ts";
import { fuse, KnowledgeBase, vector } from "../src/knowledge-base.ts";
import type { Attribute, Embedder, Filter } from "../src/types.ts";

/** Two passages are near ties under this difference of distance. */
const NEAR_TIE = 0.000001;
const COSINE = 0.9999;

export interface Expected {
  corpus: string;
  model: string;
  dimensions: number;
  top_k: number;
  cases: Case[];
  /** The slug of each document, by locator. */
  documents: Record<string, string>;
  attributes: Attribute[];
  reads: Read[];
}

interface Case {
  query: string;
  filter: Filter | null;
  embedding: number[];
  vector_ranking: string[];
  text_ranking: string[];
  results: {
    chunk_id: string;
    fragment: string;
    score: number;
    vector_rank: number | null;
    text_rank: number | null;
  }[];
}

interface Read {
  reference: string;
  options: {
    from_line?: number;
    max_lines?: number;
    max_bytes?: number;
    line_numbers?: boolean;
  };
  document: {
    locator: string;
    slug: string;
    fragment: string;
    text: string;
    total_lines: number;
    lines_returned: number;
    next_from_line: number;
    truncated: boolean;
    truncation_reason: string;
  };
}

export interface Report {
  cases: number;
  nearTies: number;
  lowestCosine: number;
  failures: string[];
}

/** Gives the vectors that Python recorded: the replay needs no model. */
export function recorded(expected: Expected): Embedder {
  const vectors = new Map(expected.cases.map((one) => [one.query, one.embedding]));
  return {
    model: expected.model,
    dimensions: expected.dimensions,
    async embed(text) {
      const found = vectors.get(text);
      if (!found) throw new Error(`no recorded vector for ${text}`);
      return found;
    },
  };
}

export async function replaySearches(
  database: Database,
  embedder: Embedder,
  expected: Expected,
): Promise<Report> {
  const report: Report = { cases: 0, nearTies: 0, lowestCosine: 1, failures: [] };
  const kb = await KnowledgeBase.open(database, embedder);
  for (const one of expected.cases) {
    report.cases++;
    const filter = one.filter ?? undefined;
    const check = (what: string, got: unknown, wanted: unknown) => {
      if (JSON.stringify(got) === JSON.stringify(wanted)) return;
      const asked = JSON.stringify([one.query.slice(0, 40), one.filter]);
      const name = `${expected.corpus} ${asked}`;
      const [a, b] = [got, wanted].map((v) => JSON.stringify(v).slice(0, 300));
      report.failures.push(`${name} ${what}: got ${a}, wanted ${b}`);
    };
    const embedding = await embedder.embed(one.query);
    const similarity = cosine(embedding, one.embedding);
    report.lowestCosine = Math.min(report.lowestCosine, similarity);
    check("cosine is high enough", similarity >= COSINE, true);

    const depth = expected.top_k * 4;
    const byVector = await kb.vectorRanking(embedding, depth, filter);
    const byText = await kb.textRanking(one.query, depth, filter);
    check("words", byText, one.text_ranking);
    const hits = await kb.search(one.query, { topK: expected.top_k, filter });
    if (JSON.stringify(byVector) !== JSON.stringify(one.vector_ranking)) {
      const near = await nearTies(database, embedding, byVector, one.vector_ranking);
      if (near) report.nearTies++;
      else check("meaning", byVector, one.vector_ranking);
      if (near) {
        // The results follow the order of the tie, so fuse the rankings of Python.
        const fused = fuse(one.vector_ranking, one.text_ranking);
        const scored = (id: string, score: number) => [id, score.toFixed(12)];
        check(
          "fusion",
          fused.slice(0, expected.top_k).map(([id, score]) => scored(id, score)),
          one.results.map((result) => scored(result.chunk_id, result.score)),
        );
        const cited = new Map(one.results.map((r) => [r.chunk_id, r.fragment]));
        const common = hits.filter((hit) => cited.has(hit.chunk.chunkId));
        check(
          "fragments",
          common.map((hit) => hit.fragment),
          common.map((hit) => cited.get(hit.chunk.chunkId)),
        );
        continue;
      }
    }
    check(
      "results",
      hits.map((hit) => [
        hit.chunk.chunkId,
        hit.fragment,
        hit.score.toFixed(12),
        hit.vectorRank,
        hit.textRank,
      ]),
      one.results.map((result) => [
        result.chunk_id,
        result.fragment,
        result.score.toFixed(12),
        result.vector_rank,
        result.text_rank,
      ]),
    );
  }
  return report;
}

/** Compares the documents, the attributes and the readings. Gives the failures. */
export async function replayReads(
  database: Database,
  expected: Expected,
): Promise<string[]> {
  const failures: string[] = [];
  const check = (what: string, got: unknown, wanted: unknown) => {
    const [a, b] = [got, wanted].map((value) => JSON.stringify(value));
    if (a === b) return;
    const [short, other] = [a, b].map((text) => text?.slice(0, 300));
    failures.push(`${expected.corpus} ${what}: got ${short}, wanted ${other}`);
  };
  const kb = await KnowledgeBase.open(database, recorded(expected));
  const listed = Object.entries(expected.documents).map(([locator, slug]) => ({
    locator,
    slug,
  }));
  const byLocator = (a: { locator: string }, b: { locator: string }) =>
    a.locator < b.locator ? -1 : 1;
  check("documents", kb.documents().sort(byLocator), listed.sort(byLocator));
  check("attributes", await kb.attributes(), expected.attributes);
  for (const { reference, options, document } of expected.reads) {
    const got = await kb.read(reference, {
      fromLine: options.from_line,
      maxLines: options.max_lines,
      maxBytes: options.max_bytes,
      lineNumbers: options.line_numbers,
    });
    check(`${reference} ${JSON.stringify(options)}`, got, {
      locator: document.locator,
      slug: document.slug,
      fragment: document.fragment,
      text: document.text,
      totalLines: document.total_lines,
      linesReturned: document.lines_returned,
      nextFromLine: document.next_from_line,
      truncated: document.truncated,
      truncationReason: document.truncation_reason,
    });
  }
  return failures;
}

/** Says whether two rankings differ only by passages at the same distance. */
export async function nearTies(
  database: Database,
  embedding: readonly number[],
  got: string[],
  wanted: string[],
): Promise<boolean> {
  if (got.length !== wanted.length) return false;
  const rows = await database.query(
    `SELECT chunk_id, array_cosine_distance(embedding, ${vector(embedding)}) AS distance
     FROM chunks`,
  );
  const distances = new Map(
    rows.map((row) => [String(row["chunk_id"]), Number(row["distance"])]),
  );
  return got.every((id, index) => {
    const other = wanted[index]!;
    if (id === other) return true;
    return Math.abs(distances.get(id)! - distances.get(other)!) < NEAR_TIE;
  });
}

function cosine(a: readonly number[], b: readonly number[]): number {
  const [normA, normB] = [Math.hypot(...a), Math.hypot(...b)];
  // A question without any known token has no direction, there and here.
  if (normA === 0 && normB === 0) return 1;
  return a.reduce((sum, value, i) => sum + value * b[i]!, 0) / (normA * normB);
}
