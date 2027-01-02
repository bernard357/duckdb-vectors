/**
 * The rows of the notes, identical to those that the Python package writes: its next
 * indexing finds nothing to change. A port of parts of `store.py` and `indexer.py`.
 */
import { createHash } from "node:crypto";
import { readFileSync, statSync } from "node:fs";

import type { Database } from "../engine.ts";
import { type Contents, examine, keywordsAreLate, originOf, vector } from "../knowledge-base.ts";
import type { Embedder } from "../types.ts";
import { posix, SIDEMATTER } from "./files.ts";
import type { Field, Settings } from "./manifest.ts";
import { display } from "./model.ts";
import { loadExtension, transaction } from "./native.ts";
import { noteFromRow, noteMetadata, type Note, readNote, readSidematter } from "./notes.ts";
import {
  dumps,
  Float,
  isMapping,
  loads,
  type Mapping,
  mapping,
  strip,
  text as show,
  type Value,
} from "./python.ts";

/** What helps to find a note, in its vector and by exact word. */
const NOTE_FIELDS: Field[] = [
  { label: "context", path: "$.memory.context" },
  { label: "keywords", path: "$.memory.keywords[*]" },
  { label: "tags", path: "$.memory.tags[*]" },
];
/** What separates two words of the keyword index, as `_TOKEN_SEPARATORS`. */
const SEPARATORS = String.raw`[!@#$%^&*()_+={}\[\]:;<>,.?~\\/\|''''"${"`"}-]+`;

/** A list as one parameter of a query. */
export const LISTED = `(SELECT unnest(from_json(?::JSON, '["VARCHAR"]')))`;

/** A note as a row of `chunks`. */
export interface NoteRow {
  note: Note;
  path: string;
  id: string;
  metadata: Mapping;
}

export function rowOf(path: string, pages: string): NoteRow {
  const source = posix(pages, path);
  const locator = `file://${source}`;
  const { note, metadata } = readNote(path, locator);
  reserve(metadata, { title: note.title });
  addAssigned(metadata, readSidematter(path).get("assigned"));
  reserve(metadata, { path: source.replace(/\.[^./]*$/, ""), locator });
  return { note, path, id: `${source}:0`, metadata };
}

/** The name `document` is ours: the other values that a person put in it stay. */
function reserve(metadata: Mapping, values: Record<string, Value>): void {
  const held = metadata.get("document");
  metadata.set("document", new Map([...(isMapping(held) ? held : []), ...mapping(values)]));
}

/** The labels that `assign_labels` writes add to those of the note. */
function addAssigned(metadata: Mapping, assigned: Value | undefined): void {
  if (!isMapping(assigned)) return;
  const union = (held: Value | undefined, added: Value | undefined) => [
    ...new Set([...names(held), ...names(added)]),
  ];
  if (names(assigned.get("topics")).length > 0) {
    metadata.set("topics", union(metadata.get("topics"), assigned.get("topics")));
  }
  const [skos, more] = [metadata.get("skos"), assigned.get("skos")];
  const added = isMapping(more) ? more.get("subject") : undefined;
  if (names(added).length > 0) {
    const held: Mapping = isMapping(skos) ? skos : new Map();
    metadata.set("skos", new Map(held).set("subject", union(held.get("subject"), added)));
  }
}

function names(value: Value | undefined): string[] {
  const items = typeof value === "string" ? [value] : Array.isArray(value) ? value : [];
  return items.flatMap((item) => (item === null ? [] : [strip(show(item))])).filter(Boolean);
}

/** Whether a vocabulary can change the labels of the note: only Python reads one. */
export function needsPython({ metadata }: NoteRow, settings: Settings): boolean {
  const skos = metadata.get("skos");
  const labelled = names(metadata.get("topics")).length > 0 || isMapping(skos);
  return settings.vocabulary && labelled;
}

// The text of a vector

async function project(
  database: Database,
  metadata: string,
  fields: Field[],
): Promise<[string, string][]> {
  const found: [string, string][] = [];
  for (const { label, path } of fields) {
    const [row] = await database.query(
      "SELECT json_extract_string(?::JSON, ?::VARCHAR) AS value",
      [metadata, path],
    );
    const value = row!["value"];
    const text = Array.isArray(value)
      ? value.filter((item) => item !== null).join(", ")
      : String(value ?? "");
    if (text !== "") found.push([label, text]);
  }
  return found;
}

function block(tags: [string, string][]): string {
  return tags.map(([label, value]) => `${label}: ${value.replaceAll("\n", "\n  ")}`).join("\n");
}

interface Texts {
  embedded: string;
  tags: string;
  noteTags: string;
}

/** What is embedded, and what the keyword index finds beside the text. */
async function textsOf(
  database: Database,
  text: string,
  metadata: Mapping,
  settings: Settings,
): Promise<Texts> {
  const json = dumps(metadata, { sorted: true });
  const bare = ({ path }: Field) => path.replace(/\[\*\]$/, "");
  const given = new Set([...settings.prefix, ...settings.suffix].map(bare));
  const own = NOTE_FIELDS.filter((field) => !given.has(bare(field)));
  const head = await project(database, json, settings.prefix);
  const tail = await project(database, json, settings.suffix);
  const noted = await project(database, json, own);
  const join = (parts: string[], between: string) => parts.filter(Boolean).join(between);
  return {
    embedded: join([block([...head, ...noted]), text, block(tail)], "\n\n"),
    tags: join([block(head), block(tail)], "\n"),
    noteTags: block(await project(database, json, NOTE_FIELDS)),
  };
}

/** The vector of a note that has no row, for a trial. */
export async function embedNote(
  database: Database,
  note: Note,
  embedder: Embedder,
  settings: Settings,
): Promise<number[]> {
  const { embedded } = await textsOf(database, note.text, noteMetadata(note), settings);
  return embedder.embed(embedded);
}

// The rows

type Attribute = [path: string, value: string, num: number, flag: boolean, type: string];

function* attributeRows(value: Value, path = "$"): Generator<Attribute> {
  if (value === null) return;
  if (isMapping(value)) {
    for (const [key, item] of value) yield* attributeRows(item, `${path}.${key}`);
  } else if (Array.isArray(value)) {
    for (const item of value) yield* attributeRows(item, `${path}[*]`);
  } else if (typeof value === "boolean") {
    yield [path, String(value), 0, value, "boolean"];
  } else if (value instanceof Float) yield [path, String(value), value.value, false, "number"];
  else if (typeof value === "number" || typeof value === "bigint") {
    yield [path, String(value), Number(value), false, "number"];
  } else yield [path, String(value), 0, false, "string"];
}

export async function writeState(database: Database, key: string, value: string): Promise<void> {
  await database.query("INSERT OR REPLACE INTO index_state VALUES (?, ?)", [key, value]);
}

/** How the configured model differs from the one of the stored vectors. */
export function difference(
  contents: Contents,
  embedder: Embedder,
): string | undefined {
  const { model, dimensions } = originOf(contents);
  if (dimensions !== embedder.dimensions) {
    return (
      `built with ${model && `${display(model)}, `}${dimensions} dimensions, but the ` +
      `configured model is ${display(embedder.model)}, ${embedder.dimensions} dimensions`
    );
  }
  if (model && model !== embedder.model) {
    return (
      `built with ${display(model)}, but the configured model is ${display(embedder.model)}`
    );
  }
  return undefined;
}

/** Refuses to compare or mix the vectors of two models. */
export function requireModel(path: string, contents: Contents, embedder: Embedder): void {
  const found = difference(contents, embedder);
  if (found === undefined) return;
  throw new Error(
    `${path} was ${found}. Set the embeddings to the model that built it, or index the ` +
      "folder again to embed every document with the configured one",
  );
}

/** Writes the rows of some notes, and takes away those of files that are gone. */
export async function writeRows(
  database: Database,
  rows: NoteRow[],
  gone: string[],
  embedder: Embedder,
  settings: Settings,
): Promise<void> {
  const contents = await examine(database);
  requireModel(settings.database, contents, embedder);
  if (!contents.columns.has("chunks.note_tags")) {
    throw new Error("an older release built the index");
  }
  const ready: { row: NoteRow; texts: Texts; etag: string }[] = [];
  for (const row of rows) {
    const texts = await textsOf(database, row.note.text, row.metadata, settings);
    const etag = createHash("sha256")
      .update(`${embedder.model}\0${embedder.dimensions}\0${texts.embedded}`)
      .digest("hex");
    if (!(await isStored(database, row, etag))) ready.push({ row, texts, etag });
  }
  const vectors: number[][] = [];
  for (const { texts } of ready) vectors.push(await embedder.embed(texts.embedded));
  // Before the first change: after a crash, the next search repairs the index.
  if (ready.length + gone.length > 0) await writeState(database, "keyword_index", "stale");
  await transaction(database, async () => {
    const [count] = await database.query("SELECT count(*)::INTEGER AS n FROM chunks");
    if (!contents.state.has("embedding_model") && !count!["n"] && ready.length > 0) {
      const { model, dimensions } = embedder;
      const record = mapping({ model, dimensions, previous: null });
      await writeState(database, "embedding_model", dumps(record, { compact: true, ascii: false }));
    }
    const ids = JSON.stringify([...gone, ...ready.map(({ row }) => row.id)]);
    await database.query(`DELETE FROM chunks WHERE chunk_id IN ${LISTED}`, [ids]);
    await database.query(`DELETE FROM chunk_attributes WHERE chunk_id IN ${LISTED}`, [ids]);
    const stamp = new Date().toISOString().slice(0, -1);
    for (const [index, { row, texts, etag }] of ready.entries()) {
      const { note, id, metadata } = row;
      await database.query(
        `INSERT INTO chunks (chunk_id, text, locator, position, title, metadata, etag,
                             stamped_at, embedding, tags, note_tags)
         VALUES (?, ?, ?, 0, ?, ?, ?, ?::VARCHAR::TIMESTAMP, ${vector(vectors[index]!)}, ?, ?)`,
        [
          ...[id, note.text, note.locator, note.title, dumps(metadata), etag, stamp],
          ...[texts.tags, texts.noteTags],
        ],
      );
      for (const attribute of attributeRows(metadata)) {
        await database.query(
          `INSERT INTO chunk_attributes (chunk_id, path, value, num, flag, type)
           VALUES (?, ?, ?, ?, ?, ?)`,
          [id, ...attribute],
        );
      }
    }
    if (ready.length > 0) await writeState(database, "projection", projection(settings));
    await updateRecord(database, contents, rows, gone, settings);
    await writeState(database, "memory_prefix", settings.memory!.prefix);
  });
}

/** Whether the index has this row already, as Python compares them. */
async function isStored(database: Database, row: NoteRow, etag: string): Promise<boolean> {
  const [held] = await database.query(
    `SELECT title, metadata::VARCHAR AS metadata FROM chunks
     WHERE chunk_id = ? AND etag = ? AND locator = ? AND position = 0`,
    [row.id, etag, row.note.locator],
  );
  if (!held || held["title"] !== row.note.title) return false;
  const stored = dumps(loads(String(held["metadata"])), { sorted: true });
  return stored === dumps(row.metadata, { sorted: true });
}

/** The fields of the vectors, for the view `kb_projection`. */
function projection({ prefix, suffix, bm25 }: Settings): string {
  const placed = (placement: string, fields: Field[]) =>
    fields.map(({ label, path }) => mapping({ placement, label, path }));
  return dumps(
    mapping({
      fields: [...placed("prefix", prefix), ...placed("suffix", suffix)],
      bm25,
      note_fields: NOTE_FIELDS.map(({ label, path }) => mapping({ label, path })),
    }),
  );
}

/** What Python keeps of each file to see the changes, when it has indexed once. */
async function updateRecord(
  database: Database,
  { state }: Contents,
  rows: NoteRow[],
  gone: string[],
  settings: Settings,
): Promise<void> {
  const raw = state.get("indexed_files");
  const record = raw === undefined ? undefined : loads(raw);
  if (!isMapping(record) || record.get("folder") !== settings.pages) return;
  const files = record.get("files");
  if (!isMapping(files)) return;
  for (const id of gone) files.delete(id.replace(/:0$/, ""));
  for (const { path } of rows) {
    files.set(
      posix(settings.pages, path),
      mapping({ file: stampOf(path), sidematter: stampOf(path + SIDEMATTER) }),
    );
  }
  record.set("changed_at", new Date().toISOString().replace("Z", "+00:00"));
  await writeState(database, "indexed_files", dumps(record, { compact: true, ascii: false }));
}

function stampOf(path: string): Value {
  const found = statSync(path, { bigint: true, throwIfNoEntry: false });
  if (!found) return null;
  const digest = createHash("sha256").update(readFileSync(path)).digest("hex");
  return [found.size, found.mtimeNs, digest];
}

/** Builds the keyword index again, when the last changes are not in it. */
export async function refreshKeywords(
  database: Database,
  settings: Settings,
): Promise<void> {
  const { state } = await examine(database);
  if (!(await keywordsAreLate(database, state))) return;
  const [noted] = await database.query("SELECT 1 AS n FROM chunks WHERE note_tags <> '' LIMIT 1");
  const columns = ["text", "title"];
  if (settings.bm25) columns.push("tags");
  if (noted) columns.push("note_tags");
  await loadExtension(database, "fts");
  await database.query(
    `PRAGMA create_fts_index('chunks', 'chunk_id', ${columns.map((one) => `'${one}'`).join(", ")},
       stemmer = 'none', stopwords = 'none', ignore = '${SEPARATORS}', overwrite = 1)`,
  );
  await writeState(database, "keyword_fields", columns.join(","));
  await writeState(database, "keyword_index", "current");
}

/** The notes of the index that meet a condition, in the order of a query. */
export async function notesWhere(
  database: Database,
  prefix: string,
  condition: string,
  params: readonly unknown[],
  rest = "",
): Promise<{ note: Note; embedding: number[] }[]> {
  const rows = await database.query(
    `SELECT text, title, metadata::VARCHAR AS metadata, locator, embedding FROM chunks
     WHERE starts_with(locator, ?) AND (${condition}) ${rest}`,
    [prefix, ...params],
  );
  return rows.flatMap((row) => {
    const note = noteFromRow(
      String(row["text"]),
      String(row["title"]),
      loads(String(row["metadata"])),
      String(row["locator"]),
    );
    return note ? [{ note, embedding: row["embedding"] as number[] }] : [];
  });
}
