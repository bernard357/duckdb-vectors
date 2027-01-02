/**
 * The tools that read a knowledge base, with the names, the arguments and the answers
 * of the MCP server. A port of parts of `mcp_server.py`, `catalog.py`, `store.py`,
 * `excerpts.py` and `corpus_profile.py`.
 */
import { createHash } from "node:crypto";
import { readFileSync, statSync } from "node:fs";
import { join } from "node:path";

import type { Database, Row } from "../engine.ts";
import { KnowledgeBaseError } from "../errors.ts";
import { bare, compileFilter, FIELDS, valid } from "../filters.ts";
import { fragmentOf, resolveReference, startLines, wrong } from "../fragments.ts";
import { type Contents, readSlugs, readVocabulary } from "../knowledge-base.ts";
import { localPath, parse } from "../locator.ts";
import { splitLines, takeLines } from "../reading.ts";
import type { Filter, Scalar } from "../types.ts";
import type { Base } from "./base.ts";
import { isFile, isInside, real } from "./files.ts";
import { casefold, compare, isMapping, loads, plainValue, strip, words } from "./python.ts";
import { LISTED } from "./rows.ts";

type Attributes = Record<string, Scalar | Scalar[]>;

function refuse(message: string): KnowledgeBaseError {
  return new KnowledgeBaseError("filter", message);
}

function whole(name: string, value: number, low: number, high = Infinity): void {
  if (Number.isInteger(value) && value >= low && value <= high) return;
  const limits = high === Infinity ? `from ${low}` : `from ${low} to ${high}`;
  throw refuse(`${name} must be a whole number ${limits}, not ${value}`);
}

// search

export interface SearchArguments {
  /** A question, or keywords. */
  query: string;
  /** 20 by default, or what the manifest says. */
  top_k?: number;
  filters?: Filter;
  /** The attributes to return with each passage, 20 at most. */
  attributes?: string[];
  /** `context` gives one numbered text to cite from. */
  format?: "json" | "context";
}

export interface Hit {
  chunk_id: string;
  fragment: string;
  locator: string;
  title: string;
  text: string;
  score: number;
  /** For a note of the memory, so that it is not taken for a document. */
  note?: { id: string; status: string; created: string };
  attributes?: Attributes;
}

export type SearchAnswer = { result: Hit[]; returned: number } | { result: string };

export async function search(
  base: Base,
  {
    query,
    top_k = base.settings.topK,
    filters,
    attributes = [],
    format = "json",
  }: SearchArguments,
): Promise<SearchAnswer> {
  requireFew(attributes);
  return base.searching(async (knowledge, database) => {
    const options = { topK: top_k, ...(filters && { filter: filters }) };
    const found = await knowledge.search(query, options);
    const ids = found.map(({ chunk }) => chunk.chunkId);
    const values = await attributesOf(database, attributes, ids);
    const prefix = base.settings.memory?.prefix;
    const hits = found.map(({ chunk, fragment, score }): Hit => {
      const { chunkId: chunk_id, locator, title, text, metadata } = chunk;
      const memory = metadata["memory"] as Record<string, string> | undefined;
      const isNote = prefix !== undefined && locator.startsWith(prefix) && memory?.["id"];
      return {
        ...{ chunk_id, fragment, locator, title, text, score },
        ...(isNote && {
          note: { id: memory["id"]!, status: memory["status"]!, created: memory["created"]! },
        }),
        ...(attributes.length > 0 && { attributes: values.get(chunk_id)! }),
      };
    });
    if (format === "context") return { result: contextOf(hits) };
    return { result: hits, returned: hits.length };
  });
}

/** A numbered text that tells a model how to cite, as `formatting.py` writes it. */
function contextOf(hits: Hit[]): string {
  const [first] = hits;
  if (!first) return "";
  const inline = (text: string) => words(text).join(" ");
  const label = (text: string) => inline(text).replaceAll("|", "\\|");
  const lines = ["# Context"];
  hits.forEach((hit, index) => {
    lines.push(
      `${index + 1}. id: ${label(hit.chunk_id)} | fragment: ${label(hit.fragment)} | ` +
        `locator: ${label(hit.locator)} | title: ${label(hit.title)}`,
      hit.text,
      "",
    );
  });
  const source = inline(first.locator).replaceAll("\\", "\\\\").replaceAll("'", "\\'");
  lines.push(
    "# Objective",
    "When you use a passage, cite it as [(<seqNo>)](citation#<chunk_id> '<source>'), " +
      `for example [(1)](citation#${first.chunk_id} '${source}').`,
  );
  return lines.join("\n").trimEnd();
}

// The attributes of the passages

function requireFew(names: string[]): void {
  if (names.length > 20) throw refuse("give 20 attributes at most");
}

const IN_ANSWERS = "each item that `search` and `list_chunks` return has it";
/** Where an agent finds each built-in field, since it is not an attribute. */
const ADVICE: Record<string, string> = {
  text: "`search` and `list_chunks` return it",
  locator: IN_ANSWERS,
  title: IN_ANSWERS,
  position: "`list_chunks` returns it",
  indexed_at: "it only works in `filters`",
  cluster_group: "it only works in `filters`",
};

/** The stored paths of the attributes, each with the name that was asked. */
async function pathsOf(database: Database, names: string[]): Promise<Map<string, string>> {
  const found = new Map<string, string>();
  if (names.length === 0) return found;
  const stored = new Map<string, string[]>();
  for (const { path } of await database.query(
    "SELECT DISTINCT path FROM chunk_attributes ORDER BY path",
  )) {
    const name = bare(String(path));
    stored.set(name, [...(stored.get(name) ?? []), String(path)]);
  }
  for (const name of names) {
    if (FIELDS.has(name) || name === "cluster_group") {
      const other = stored.has(name) ? `; write '$.${name}' for the attribute of that name` : "";
      throw refuse(`'${name}' is a built-in field, not an attribute: ${ADVICE[name]}${other}`);
    }
    const paths = stored.get(bare(name));
    if (!paths) {
      const names = valid(bare(name), stored.keys());
      throw refuse(`unknown attribute '${name}'; valid attributes: ${names}`);
    }
    for (const path of paths) found.set(path, name);
  }
  return found;
}

/** The values of the attributes, by passage. One that is a list is always a list. */
async function attributesOf(
  database: Database,
  names: string[],
  ids: string[],
): Promise<Map<string, Attributes>> {
  const paths = await pathsOf(database, names);
  const held = new Map(ids.map((id) => [id, new Map<string, Map<string, Scalar>>()]));
  const lists = new Set<string>();
  if (paths.size > 0) {
    const rows = await database.query(
      `SELECT chunk_id, path, type, num, flag, value FROM chunk_attributes
       WHERE path IN ${LISTED} AND chunk_id IN ${LISTED}
       GROUP BY ALL ORDER BY chunk_id, path, type, num, flag, value`,
      [JSON.stringify([...paths.keys()]), JSON.stringify(ids)],
    );
    for (const { chunk_id, path, type, num, flag, value } of rows) {
      const name = paths.get(String(path))!;
      const attributes = held.get(String(chunk_id))!;
      const values = attributes.get(name) ?? new Map<string, Scalar>();
      const typed = type === "number" ? Number(num) : type === "boolean" ? Boolean(flag) : value;
      attributes.set(name, values.set(`${type}\0${value}`, typed as Scalar));
      if (String(path).endsWith("[*]")) lists.add(`${chunk_id}\0${name}`);
    }
  }
  return new Map(
    [...held].map(([id, attributes]) => [
      id,
      Object.fromEntries(
        names.flatMap((name) => {
          const values = [...(attributes.get(name)?.values() ?? [])];
          if (values.length === 0) return [];
          const several = values.length > 1 || lists.has(`${id}\0${name}`);
          return [[name, several ? values : values[0]!]];
        }),
      ),
    ]),
  );
}

// list_chunks

export interface ListChunksArguments {
  /** Each passage matches alone. */
  filters?: Filter;
  /** The attributes to return with each passage, 20 at most. */
  attributes?: string[];
  /** `indexed_at` gives the latest first. */
  order?: "reading" | "indexed_at";
  /** 20 by default, 100 at most. */
  limit?: number;
  /** `next_cursor` of the previous page of the same request. */
  cursor?: string;
  /** Return the words around each match of `text`, and not the whole passages. */
  excerpts?: boolean;
}

export interface ListedChunk {
  chunk_id: string;
  fragment: string;
  locator: string;
  position: number;
  title: string;
  text?: string;
  excerpts?: string[];
  excerpts_truncated?: true;
  attributes?: Attributes;
}

export interface ListChunksAnswer {
  chunks: ListedChunk[];
  returned: number;
  total: number;
  next_cursor: string | null;
}

const ORDERS = {
  reading: "locator, position, chunk_id",
  indexed_at: "stamped_at DESC NULLS LAST, locator, position, chunk_id",
};

export async function listChunks(
  base: Base,
  {
    filters,
    attributes = [],
    order = "reading",
    limit = 20,
    cursor,
    excerpts = false,
  }: ListChunksArguments = {},
): Promise<ListChunksAnswer> {
  requireFew(attributes);
  whole("limit", limit, 1, 100);
  if (!Object.hasOwn(ORDERS, order)) throw refuse("order must be reading or indexed_at");
  return base.reading(async (database) => {
    await pathsOf(database, attributes); // refuse a wrong name before reading
    const { text: where, params } =
      filters === undefined
        ? { text: "true", params: [] }
        : compileFilter(filters, await readVocabulary(database));
    const [counted] = await database.query(
      `SELECT count(*)::INTEGER AS total FROM chunks WHERE ${where}`,
      params,
    );
    const request = [order, filters ?? null, attributes, excerpts, await identityOf(database)];
    const offset = cursor === undefined ? 0 : offsetOf(cursor, digest(request));
    const rows = await database.query(
      // The number of a passage counts those that the filter leaves out.
      `SELECT * FROM (
         SELECT chunk_id, locator, position::INTEGER AS position, title, text, stamped_at,
                row_number() OVER (
                  PARTITION BY locator ORDER BY position, chunk_id)::INTEGER AS number
         FROM chunks)
       WHERE chunk_id IN (SELECT chunk_id FROM chunks WHERE ${where})
       ORDER BY ${ORDERS[order]} LIMIT ${limit} OFFSET ${offset}`,
      params,
    );
    const ids = rows.map((row) => String(row["chunk_id"]));
    const parts = excerpts ? await excerptsOf(database, filters, ids) : undefined;
    const values = await attributesOf(database, attributes, ids);
    const slugs = await readSlugs(database);
    const total = Number(counted!["total"]);
    const end = offset + rows.length;
    return {
      chunks: rows.map((row): ListedChunk => {
        const [chunk_id, locator] = [String(row["chunk_id"]), String(row["locator"])];
        return {
          chunk_id,
          fragment: fragmentOf(slugs.get(locator)!, Number(row["number"])),
          locator,
          position: Number(row["position"]),
          title: String(row["title"]),
          ...(parts ? parts.get(chunk_id) : { text: String(row["text"]) }),
          ...(attributes.length > 0 && { attributes: values.get(chunk_id)! }),
        };
      }),
      returned: rows.length,
      total,
      next_cursor: rows.length > 0 && end < total ? cursorOf(digest(request), end) : null,
    };
  });
}

/** What changes with the index: an offset is exact for this index only. */
async function identityOf(database: Database): Promise<unknown[]> {
  const [row] = await database.query(
    "SELECT count(*)::INTEGER AS n, max(stamped_at)::VARCHAR AS latest FROM chunks",
  );
  return [row!["n"], row!["latest"]];
}

function digest(value: unknown): string {
  return createHash("sha256").update(JSON.stringify(value)).digest("hex").slice(0, 16);
}

function cursorOf(request: string, offset: number): string {
  return Buffer.from(JSON.stringify([request, offset])).toString("base64url");
}

function offsetOf(cursor: string, expected: string): number {
  let given: unknown;
  try {
    given = JSON.parse(Buffer.from(cursor, "base64url").toString());
  } catch {
    given = undefined;
  }
  if (!Array.isArray(given)) {
    throw refuse("invalid cursor: pass the next_cursor of the previous page as it is");
  }
  const [request, offset] = given as unknown[];
  if (request === expected && Number.isInteger(offset) && Number(offset) >= 0) {
    return Number(offset);
  }
  throw refuse(
    "this cursor is stale, since the index or the request changed: start again without " +
      "cursor",
  );
}

const MAX_EXCERPTS = 5;
const AROUND = 80;
const MATCH_CHARACTERS = 400;
/** Two characters that Unicode keeps out of every text. */
const [OPEN, CLOSE] = ["\ufdd0", "\ufdd1"];

type Excerpts = Pick<ListedChunk, "excerpts" | "excerpts_truncated">;

/** DuckDB marks the matches, so that an excerpt shows what the filter selected. */
async function excerptsOf(
  database: Database,
  filters: Filter | undefined,
  ids: string[],
): Promise<Map<string, Excerpts>> {
  const asked = filters?.["text"];
  const found: string[] = [];
  const constraint = typeof asked === "object" && asked !== null ? asked : {};
  if (constraint.matches !== undefined) found.push(`(?:${constraint.matches})`);
  for (const [value, start] of [
    [constraint.contains, ""],
    [constraint.prefix, "\\A"],
  ] as const) {
    if (!value) continue;
    const [row] = await database.query("SELECT regexp_escape(?::VARCHAR) AS escaped", [value]);
    found.push(start + String(row!["escaped"]));
  }
  if (found.length === 0) {
    throw refuse(
      "'excerpts' shows the matches of a condition on the text: add one to 'filters', " +
        "such as {'text': {'contains': 'compile_filters'}}",
    );
  }
  const options = constraint.caseInsensitive ? "gi" : "g";
  const rows = await database.query(
    `SELECT chunk_id, regexp_replace(text, ?, '${OPEN}\\0${CLOSE}', '${options}') AS marked
     FROM chunks WHERE chunk_id IN ${LISTED}`,
    [found.join("|"), JSON.stringify(ids)],
  );
  return new Map(rows.map((row) => [String(row["chunk_id"]), cut(String(row["marked"]))]));
}

/** The excerpts of a text whose matches are between two marks. */
function cut(marked: string): Excerpts {
  const text: string[] = [];
  const windows: [start: number, end: number][] = [];
  let from = 0;
  // By character: a window never cuts an emoji.
  for (const character of marked) {
    if (character === OPEN) from = text.length;
    else if (character !== CLOSE) text.push(character);
    else if (text.length > from) {
      const end = Math.min(text.length, from + MATCH_CHARACTERS) + AROUND;
      const start = Math.max(0, from - AROUND);
      const last = windows.at(-1);
      if (last && start <= last[1]) last[1] = Math.max(last[1], end);
      else windows.push([start, end]);
    }
  }
  const excerpts = windows
    .slice(0, MAX_EXCERPTS)
    .map(
      ([start, end]) =>
        (start > 0 ? "…" : "") +
        strip(text.slice(start, end).join("")) +
        (end < text.length ? "…" : ""),
    );
  return { excerpts, ...(windows.length > MAX_EXCERPTS && { excerpts_truncated: true }) };
}

// read_document

export interface ReadDocumentArguments {
  /** A locator, a slug, a fragment or a chunk id. */
  reference: string;
  /** From 1. */
  from_line?: number;
  max_lines?: number;
  max_bytes?: number;
  /** True by default. */
  line_numbers?: boolean;
}

export interface ReadDocumentAnswer {
  locator: string;
  slug: string;
  fragment: string;
  text: string;
  total_lines: number;
  lines_returned: number;
  next_from_line: number;
  truncated: boolean;
  truncation_reason: "" | "max_lines" | "max_bytes";
  /** Made of the passages: the file is gone, and its markup too. */
  reassembled: boolean;
  /** True when the file is newer than the index. */
  stale: boolean | null;
}

export async function readDocument(
  base: Base,
  { reference, from_line, max_lines, max_bytes, line_numbers = true }: ReadDocumentArguments,
): Promise<ReadDocumentAnswer> {
  const { settings } = base;
  if (!reference) throw wrong("pass a reference: a locator, slug, fragment or chunk id");
  for (const [name, value] of Object.entries({ from_line, max_lines, max_bytes })) {
    if (value !== undefined) whole(name, value, 1);
  }
  return base.reading(async (database) => {
    const slugs = await readSlugs(database);
    const { locator, chunkId, number = 1 } = resolveReference(reference, slugs);
    const slug = slugs.get(locator)!;
    const rows = await database.query(
      "SELECT chunk_id, text FROM chunks WHERE locator = ? ORDER BY position, chunk_id",
      [locator],
    );
    let place =
      chunkId === undefined ? number : rows.findIndex((row) => row["chunk_id"] === chunkId) + 1;
    if (place < 1 || place > rows.length) {
      throw wrong(
        chunkId === undefined
          ? `no chunk ${slug}#${number}; the document has ${rows.length} chunks (1-${rows.length})`
          : `no chunk '${chunkId}' in '${locator}'`,
      );
    }
    const passages = rows.map((row) => String(row["text"]));
    const file = fileOf(settings.pages, settings.database, locator);
    const text = file?.text ?? passages.join("\n");
    const lines = splitLines(text);
    let first = from_line ?? 1;
    if (from_line !== undefined || place > 1) {
      const starts = startLines(text, passages);
      if (from_line === undefined) first = starts[place - 1]!;
      // The last passage that starts at this line or before.
      else place = Math.max(1, starts.filter((line) => line <= from_line).length);
    }
    const available = lines.slice(first - 1);
    const limits = {
      maxBytes: max_bytes ?? settings.getMaxBytes,
      ...(max_lines !== undefined && { maxLines: max_lines }),
    };
    const { taken, reason } = takeLines(available, limits, settings.getHardMaxBytes);
    const truncated = taken.length < available.length;
    return {
      locator,
      slug,
      fragment: fragmentOf(slug, place),
      text: taken
        .map((line, at) => (line_numbers ? `${String(first + at).padStart(6)}  ${line}` : line))
        .join("\n"),
      total_lines: lines.length,
      lines_returned: taken.length,
      next_from_line: truncated && taken.length > 0 ? first + taken.length : lines.length,
      truncated,
      truncation_reason: truncated ? reason : "",
      reassembled: file === undefined,
      stale: file?.stale ? true : null,
    };
  });
}

/** The file behind a locator, or nothing when it is gone. */
function fileOf(
  pages: string,
  database: string,
  locator: string,
): { text: string; stale: boolean } | undefined {
  const parsed = parse(locator);
  if (parsed && !parsed.locator.startsWith("file://")) return undefined;
  const path = real(join(pages, parsed?.path ?? locator));
  if (!isInside(path, pages)) throw wrong(`'${locator}' is outside the pages folder '${pages}'`);
  if (!isFile(path)) return undefined;
  const data = readFileSync(path);
  if (data.includes(0)) throw wrong(`'${locator}' is not a text document`);
  const text = new TextDecoder("utf-8", { ignoreBOM: true }).decode(data);
  const stale = statSync(path).mtimeMs > statSync(database).mtimeMs;
  return { text: splitLines(text).join("\n"), stale };
}

// describe_database

export interface DescribeDatabaseAnswer {
  title: string;
  description: string | null;
  documents: number;
  chunks: number;
  indexed_at: string | null;
  folders: { value: string; documents: number }[];
  topics: { value: string; documents: number }[];
  sample_titles: string[];
  attributes: number;
  concepts: number;
  embedding: { model: string; dimensions: number } | null;
  prefix_fields: string[];
  suffix_fields: string[];
  cluster_drafts: string[];
  /** Null before the first document. */
  profile: Profile | null;
  memory?: { active_notes: number; writable: boolean };
  /** Node never indexes the documents: `last_job` is the one of Python. */
  indexing: Record<string, unknown>;
}

const SHOWN = 10;

export async function describeDatabase(base: Base): Promise<DescribeDatabaseAnswer> {
  const { title, description, memory } = base.settings;
  const nothing = {
    documents: 0,
    chunks: 0,
    indexed_at: null,
    folders: [],
    topics: [],
    sample_titles: [],
    attributes: 0,
    concepts: 0,
    embedding: null,
    prefix_fields: [],
    suffix_fields: [],
    cluster_drafts: [],
  };
  const described = await base
    .reading(async (database, contents) => ({
      figures: await overview(database, contents),
      profile: await profileOf(database, contents),
      active: memory ? await countActive(database, memory.prefix) : 0,
      job: lastJob(contents),
    }))
    .catch((error: unknown) => {
      if (!(error instanceof KnowledgeBaseError) || error.code !== "empty") throw error;
      return { figures: nothing, profile: null, active: 0, job: null };
    });
  return {
    title,
    description,
    ...described.figures,
    profile: described.profile,
    ...(memory && { memory: { active_notes: described.active, writable: memory.write } }),
    indexing: {
      state: "idle",
      folder: null,
      files_done: 0,
      files_total: 0,
      chunks: 0,
      embedded: 0,
      reused: 0,
      started_at: null,
      ended_at: null,
      error: null,
      last_job: described.job,
    },
  };
}

type Figures = Omit<
  DescribeDatabaseAnswer,
  "title" | "description" | "profile" | "memory" | "indexing"
>;

async function overview(database: Database, { columns, state }: Contents): Promise<Figures> {
  const one = async (sql: string): Promise<Row> => (await database.query(sql))[0]!;
  const largest = async (sql: string) =>
    (
      await database.query(
        `SELECT value, count(DISTINCT locator)::INTEGER AS documents FROM (${sql})
         GROUP BY value ORDER BY documents DESC, value LIMIT ${SHOWN}`,
      )
    ).map((row) => ({ value: String(row["value"]), documents: Number(row["documents"]) }));
  const counts = await one(
    `SELECT count(DISTINCT locator)::INTEGER AS documents, count(*)::INTEGER AS chunks,
            strftime(max(stamped_at), '%Y-%m-%dT%H:%M:%S.%f') AS latest FROM chunks`,
  );
  const titles = await database.query(
    `SELECT picked.locator, any_value(a.value) AS title
     FROM (SELECT DISTINCT locator FROM chunks ORDER BY md5(locator), locator
           LIMIT ${SHOWN}) AS picked
     JOIN chunks AS c USING (locator)
     LEFT JOIN chunk_attributes AS a
       ON a.chunk_id = c.chunk_id AND a.path = '$.document.title'
     GROUP BY picked.locator ORDER BY picked.locator`,
  );
  const attributes = await one(
    `SELECT count(DISTINCT replace(path, '[*]', ''))::INTEGER AS n FROM chunk_attributes`,
  );
  const concepts = columns.has("concepts.iri")
    ? await one("SELECT count(*)::INTEGER AS n FROM concepts")
    : { n: 0 };
  const drafts = columns.has("cluster_members.chunk_id")
    ? await database.query("SELECT name FROM cluster_drafts ORDER BY name")
    : [];
  const record = JSON.parse(state.get("embedding_model") ?? "null");
  const projection = JSON.parse(state.get("projection") ?? "{}") as {
    fields?: { placement: string; path: string }[];
  };
  const fields = (placement: string) =>
    (projection.fields ?? [])
      .filter((field) => field.placement === placement)
      .map(({ path }) => bare(path));
  const latest = counts["latest"];
  return {
    documents: Number(counts["documents"]),
    chunks: Number(counts["chunks"]),
    indexed_at: latest === null ? null : `${String(latest).replace(/\.0+$/, "")}Z`,
    // A folder is written as the start of a locator, to use it as a prefix.
    folders: await largest(
      `SELECT regexp_extract(locator, '^[a-z]+://(?:[^/]+/)?') AS value, locator FROM chunks`,
    ),
    topics: await largest(
      `SELECT a.value, c.locator FROM chunk_attributes AS a JOIN chunks AS c USING (chunk_id)
       WHERE a.path IN ('$.topics', '$.topics[*]') AND a.value <> ''`,
    ),
    sample_titles: titles.map((row) => {
      const name = localPath(String(row["locator"])).split("/").at(-1);
      const title = [...String(row["title"] || name)];
      return title.length <= 60 ? title.join("") : `${title.slice(0, 59).join("")}…`;
    }),
    attributes: Number(attributes["n"]),
    concepts: Number(concepts["n"]),
    embedding: record && { model: record.model, dimensions: record.dimensions },
    prefix_fields: fields("prefix"),
    suffix_fields: fields("suffix"),
    cluster_drafts: drafts.map((row) => String(row["name"])),
  };
}

async function countActive(database: Database, prefix: string): Promise<number> {
  const [row] = await database.query(
    `SELECT count(*)::INTEGER AS n FROM chunks WHERE starts_with(locator, ?)
       AND json_extract_string(metadata, '$.memory.status') = 'active'`,
    [prefix],
  );
  return Number(row!["n"]);
}

const JOB = {
  version: 1,
  run_id: "",
  status: "running",
  folder: "",
  recursive: false,
  started_at: "",
  updated_at: "",
  files_done: 0,
  files_total: 0,
  chunks: 0,
  embedded: 0,
  reused: 0,
  written: 0,
  pruned: 0,
  error: null as string | null,
};

/** The last indexing. The file was free to open, so a job that runs is gone. */
function lastJob({ state }: Contents): typeof JOB | null {
  const raw = state.get("index_job");
  if (!raw) return null;
  const updated_at = new Date().toISOString().replace("Z", "+00:00");
  const interrupted = { ...JOB, status: "interrupted", updated_at };
  let job: typeof JOB;
  try {
    job = { ...JOB, ...JSON.parse(raw) };
  } catch (error) {
    return { ...interrupted, error: `unreadable index job record: ${error}` };
  }
  if (job.version !== JOB.version) {
    const error = `unsupported index job version: ${job.version}`;
    return { ...interrupted, version: job.version, error };
  }
  if (job.status !== "running") return job;
  const error = job.error || "the process that ran this job is gone";
  return { ...job, status: "interrupted", updated_at, error };
}

// The profile of the corpus

export interface Profile {
  formats: { format: string; documents: number; chunks: number; bytes: number | null }[];
  copies: { documents: string[]; reason: "same text" | "transcoded page" }[];
  copies_total: number;
  without_heading: string[];
  without_heading_total: number;
}

/** The most copies and pages that an answer names; the totals count them all. */
const NAMED = 20;
/** Files that people transcode to Markdown. */
const ORIGINALS = [
  ...[".doc", ".docx", ".odt", ".rtf", ".pdf", ".html", ".htm"],
  ...[".ppt", ".pptx", ".odp", ".xls", ".xlsx", ".ods"],
];

function suffixOf(path: string): string {
  return /[^/](\.[^./]+)$/.exec(path)?.[1] ?? "";
}

async function profileOf(database: Database, { state }: Contents): Promise<Profile> {
  const rows = await database.query(
    `SELECT locator, count(*)::INTEGER AS chunks,
            string_agg(text, ' ' ORDER BY position, chunk_id) AS text,
            bool_and(coalesce(json_extract_string(metadata, '$.section_path') = '', false))
              AS bare,
            any_value(json_extract_string(metadata, '$.origin.path')) AS origin
     FROM chunks WHERE locator <> '' GROUP BY locator ORDER BY locator`,
  );
  const sizes = new Map<string, number>();
  const record = state.get("indexed_files");
  const files = record === undefined ? undefined : loads(record);
  const held = isMapping(files) ? files.get("files") : undefined;
  for (const [name, stamps] of isMapping(held) ? held : []) {
    const file = isMapping(stamps) ? stamps.get("file") : undefined;
    if (Array.isArray(file)) sizes.set(name, Number(plainValue(file[0]!)));
  }
  const formats = new Map<string, Profile["formats"][0]>();
  const texts = new Map<string, string[]>();
  const origins = new Map<string, string>();
  const headless: string[] = [];
  const every: string[] = [];
  for (const row of rows) {
    const path = localPath(String(row["locator"]));
    every.push(path);
    const format = suffixOf(path).toLowerCase() || "none";
    const bytes = sizes.size > 0 ? 0 : null;
    const counted = formats.get(format) ?? { format, documents: 0, chunks: 0, bytes };
    counted.documents += 1;
    counted.chunks += Number(row["chunks"]);
    if (counted.bytes !== null) counted.bytes += sizes.get(path) ?? 0;
    formats.set(format, counted);
    const text = casefold(words(String(row["text"])).join(" "));
    if (text) {
      const key = createHash("sha256").update(text).digest("hex");
      texts.set(key, [...(texts.get(key) ?? []), path]);
    }
    if (row["bare"]) headless.push(path);
    if (row["origin"]) origins.set(path, String(row["origin"]));
  }
  const copies: Profile["copies"] = [...texts.values()]
    .filter((paths) => paths.length > 1)
    .map((paths) => ({ documents: paths.sort(compare), reason: "same text" }));
  const same = copies.map(({ documents }) => documents);
  for (const pair of transcoded(every.sort(compare), origins)) {
    if (same.some((paths) => pair.every((path) => paths.includes(path)))) continue;
    copies.push({ documents: pair, reason: "transcoded page" });
  }
  copies.sort((a, b) => compareLists(a.documents, b.documents));
  return {
    formats: [...formats.values()].sort(
      (a, b) => b.documents - a.documents || compare(a.format, b.format),
    ),
    copies: copies.slice(0, NAMED),
    copies_total: copies.length,
    without_heading: headless.slice(0, NAMED),
    without_heading_total: headless.length,
  };
}

/** The originals that are indexed beside their Markdown page. */
function transcoded(paths: string[], origins: Map<string, string>): [string, string][] {
  return paths.flatMap((page) => {
    const suffix = suffixOf(page);
    if (![".md", ".markdown"].includes(suffix.toLowerCase())) return [];
    const stem = page.slice(0, -suffix.length);
    const names = new Set([stem, ...ORIGINALS.map((one) => stem + one)]);
    // The path of an origin starts anywhere outside of the pages.
    const source = origins.get(page);
    return paths
      .filter((path) => path !== page && ORIGINALS.includes(suffixOf(path).toLowerCase()))
      .filter((path) => names.has(path) || (source && `/${source}`.endsWith(`/${path}`)))
      .map((path): [string, string] => [path, page]);
  });
}

function compareLists(a: string[], b: string[]): number {
  const at = a.findIndex((item, index) => item !== b[index]);
  if (at < 0) return a.length - b.length;
  return b[at] === undefined ? 1 : compare(a[at]!, b[at]);
}
