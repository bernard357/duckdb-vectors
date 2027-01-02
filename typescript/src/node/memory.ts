/**
 * The memory of an agent: notes that it writes and finds. A port of `memory.py` and
 * of the tools `remember` and `recall` of the MCP server.
 *
 * The files are the truth, and the database is their index. A call checks everything
 * first, under the lock of the writers, then writes the files, then the rows.
 */
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { basename, dirname, join } from "node:path";

import type { Database, Row } from "../engine.ts";
import { type ErrorCode, KnowledgeBaseError } from "../errors.ts";
import { bare, compileFilter, valid } from "../filters.ts";
import { examine, readVocabulary } from "../knowledge-base.ts";
import { parse } from "../locator.ts";
import type { Embedder, Filter } from "../types.ts";
import type { Base } from "./base.ts";
import {
  decode,
  isFile,
  isInside,
  markdownFiles,
  posix,
  readOr,
  real,
  replaceFile,
  SIDEMATTER,
  unix,
} from "./files.ts";
import { leadsElsewhere, type Memory, type Settings } from "./manifest.ts";
import { createFile, openFile, takeLock } from "./native.ts";
import {
  type CleanNote,
  cleaned,
  InvalidNoteError,
  LINK_TYPES,
  type Links,
  newId,
  type Note,
  type NoteIn,
  noteText,
  plain,
  type ReadNote,
  readNote,
  splitFrontMatter,
  targets,
  withAttributes,
} from "./notes.ts";
import { compare, repr } from "./python.ts";
import { embedNote, LISTED, needsPython, type NoteRow, notesWhere, requireModel, rowOf, writeRows } from "./rows.ts";
import { LayoutError } from "./yaml.ts";

const MAX_NOTES = 20;
const MAX_RECALLED = 20;
const MAX_CLOSE = 5;

export interface RememberArguments {
  /** 1 to 20 notes: all are written, or none. */
  notes: NoteIn[];
  /** Check, and write nothing. */
  dry_run?: boolean;
}

export interface CloseNote {
  id: string;
  title: string;
  context: string;
  status: Note["status"];
  version: string;
  similarity: number;
  probable_duplicate: boolean;
}

export interface RememberedNote {
  id: string;
  version?: string;
  /** `exists` when an active note has the same text already. */
  outcome: "written" | "exists" | "planned";
  searchable: boolean;
  /** Why the note is not searchable yet. It is in its files. */
  reason?: string;
  /** The notes that resemble it, to correct, link or supersede. */
  close?: CloseNote[];
  /** Its new tags, with the tags that are another spelling of them. */
  close_tags?: Record<string, string[]>;
}

export interface RememberAnswer {
  written: boolean;
  notes: RememberedNote[];
  next?: string;
}

export interface RecallArguments {
  /** A question, or keywords. Without it, the latest notes come. */
  query?: string;
  /** The notes to read, 20 at most, alone. */
  ids?: string[];
  filters?: Filter;
  /** 8 by default, 20 at most. */
  top_k?: number;
}

export interface RecalledNote
  extends Omit<Note, "revision" | "sources" | "observed" | "origin"> {
  observed?: string;
  origin?: string[];
  linked_from: Links;
}

export interface RecallAnswer {
  notes: RecalledNote[];
  returned: number;
  /** Whether others match. */
  more: boolean;
  /** The ids that no note has, each with the closest ones. */
  unknown?: Record<string, string>;
  next?: string;
}

function refuse(code: ErrorCode, message: string): KnowledgeBaseError {
  return new KnowledgeBaseError(code, message);
}

function memoryOf({ memory }: Settings): Memory {
  if (memory) return memory;
  throw refuse(
    "no-memory",
    "this knowledge base has no memory: its owner can add a section `memory` to the " +
      "manifest",
  );
}

// What is given

const NEEDED = ["text", "title", "kind", "keywords", "tags", "context"];
const LISTS = ["keywords", "tags", "origin"];
const NAMES = [...NEEDED, "observed", "origin", "links"];

/** The notes come from a language model: their form is checked before their rules. */
function wellFormed(notes: unknown): CleanNote[] {
  const given = Array.isArray(notes) ? notes : [];
  if (given.length < 1 || given.length > MAX_NOTES) {
    throw refuse("invalid", `give 1 to ${MAX_NOTES} notes, not ${given.length}`);
  }
  const ready: CleanNote[] = [];
  const problems: string[] = [];
  given.forEach((note: unknown, index) => {
    const wrong = formProblems(note);
    if (wrong.length === 0) {
      const { note: clean, problems: found } = cleaned(note as NoteIn);
      ready.push(clean);
      wrong.push(...found);
    }
    problems.push(...wrong.map((problem) => `note ${index + 1}: ${problem}`));
  });
  if (problems.length > 0) throw refuse("invalid", problems.join("\n"));
  return ready;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isTexts(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

function formProblems(note: unknown): string[] {
  if (!isObject(note)) return [`must be an object with ${NEEDED.join(", ")}`];
  const unknown = Object.keys(note).filter((name) => !NAMES.includes(name));
  if (unknown.length > 0) {
    const names = unknown.sort(compare).map(repr).join(", ");
    return [`unknown field ${names}; use ${NAMES.join(", ")}`];
  }
  return NAMES.flatMap((name) => {
    const value = note[name];
    if (value === undefined) return NEEDED.includes(name) ? [`${name}: is missing`] : [];
    if (name === "links") return linkProblems(value);
    if (LISTS.includes(name)) return isTexts(value) ? [] : [`${name}: must be a list of texts`];
    return typeof value === "string" ? [] : [`${name}: must be a text`];
  });
}

function linkProblems(links: unknown): string[] {
  const types = LINK_TYPES.join(", ");
  if (!isObject(links)) return [`links: must be ids by type: ${types}`];
  return Object.entries(links).flatMap(([type, ids]) => {
    if (!(LINK_TYPES as readonly string[]).includes(type)) {
      return [`links: has the unknown type ${repr(type)}; use ${types}`];
    }
    return isTexts(ids) ? [] : [`links.${type}: must be a list of ids`];
  });
}

// The files

/** The notes of the folder, read again at each call: people change and move files. */
class Shelf {
  readonly #settings: Settings;
  readonly #texts = new Map<string, string>();
  readonly #ids = new Map<string, string[]>();

  constructor(settings: Settings) {
    this.#settings = settings;
    for (const path of markdownFiles(memoryOf(settings).folder)) {
      let content: string;
      try {
        content = unix(decode(readFileSync(path)));
      } catch {
        continue; // Not a note: indexing and doctor report it.
      }
      const [front, body] = splitFrontMatter(content);
      this.#texts.set(path, plain(body));
      const ids = front.matchAll(/\bid["']?:\s*["']?([a-z0-9-]+)/g);
      for (const id of new Set([...ids].map((found) => found[1]!))) {
        this.#ids.set(id, [...(this.#ids.get(id) ?? []), path]);
      }
    }
  }

  /** Every id that a new note cannot take. */
  names(): Set<string> {
    const files = [...this.#texts.keys()].map((path) => basename(path).replace(/\.[^.]*$/, ""));
    return new Set([...this.#ids.keys(), ...files]);
  }

  #read(path: string): ReadNote | undefined {
    try {
      return readNote(path, `file://${posix(this.#settings.pages, path)}`);
    } catch (error) {
      // A file can go away, and a person can write one that is not a note.
      if (error instanceof InvalidNoteError || "code" in (error as Error)) return undefined;
      throw error;
    }
  }

  find(id: string): { path: string; read: ReadNote } {
    const found = (this.#ids.get(id) ?? []).flatMap((path) => {
      const read = this.#read(path);
      return read?.note.id === id ? [{ path, read }] : [];
    });
    if (found.length > 1) {
      const files = found.map(({ read }) => read.note.locator).join(" and ");
      throw refuse(
        "ambiguous",
        `the id ${repr(id)} is in ${files}: a person must give another id to one of them`,
      );
    }
    if (found[0]) return found[0];
    const near = this.#ids.size > 0 ? `; the closest ids are ${valid(id, this.#ids.keys())}` : "";
    throw refuse("unknown-note", `no note has the id ${repr(id)}${near}`);
  }

  /** The active note that has exactly this text. */
  sameText(text: string): Note | undefined {
    for (const [path, held] of this.#texts) {
      const note = held === text ? this.#read(path)?.note : undefined;
      if (note?.status === "active") return note;
    }
    return undefined;
  }
}

interface Change {
  path: string;
  text: string;
  isNew: boolean;
}

interface Result {
  note: Note;
  outcome: RememberedNote["outcome"];
  reason: string;
}

/** Everything that the call changes, or a refusal. */
function planned(
  notes: CleanNote[],
  shelf: Shelf,
  settings: Settings,
  dryRun: boolean,
): { results: Result[]; changes: Change[] } {
  const now = new Date().toISOString().replace(/\.\d+Z$/, "Z");
  const taken = shelf.names();
  const results: Result[] = [];
  const changes: Change[] = [];
  const replaced = new Map<string, { path: string; read: ReadNote }>();
  for (const note of notes) {
    const same =
      shelf.sameText(note.text) ?? results.find((one) => one.note.text === note.text)?.note;
    if (same) {
      results.push({ note: same, outcome: "exists", reason: "" });
      continue;
    }
    for (const target of targets(note.links)) {
      const found = shelf.find(target);
      if (note.links.supersedes?.includes(target)) replaced.set(target, found);
    }
    const { stored, files } = newFiles(note, now, taken, settings);
    taken.add(stored.id);
    changes.push(...files);
    results.push({ note: stored, outcome: dryRun ? "planned" : "written", reason: "" });
  }
  for (const { path, read } of replaced.values()) {
    if (read.note.status !== "superseded") changes.push(superseded(path, read, now));
  }
  return { results, changes };
}

function requireInside(path: string): void {
  if (real(path) !== path) throw refuse("outside", leadsElsewhere(path));
}

/**
 * A new note with its id, and its two files, the sidematter first. Indexing ignores a
 * sidematter file alone, so that a crash between both leaves no half note.
 */
function newFiles(
  note: CleanNote,
  now: string,
  taken: Set<string>,
  settings: Settings,
): { stored: Note; files: Change[] } {
  const year = join(memoryOf(settings).folder, now.slice(0, 4));
  requireInside(year);
  const held = new Set(taken);
  let id = newId(now, note.title, held);
  while (existsSync(join(year, `${id}.md`)) || existsSync(join(year, `${id}.md${SIDEMATTER}`))) {
    held.add(id);
    id = newId(now, note.title, held);
  }
  const path = join(year, `${id}.md`);
  const stored: Note = {
    ...note,
    id,
    version: "",
    status: "active",
    created: now,
    updated: now,
    updated_by: "agent",
    revision: 1,
    sources: sourcesOf(settings.pages, note.origin),
    locator: `file://${posix(settings.pages, path)}`,
  };
  return {
    stored,
    files: [
      { path: path + SIDEMATTER, text: withAttributes("", stored), isNew: true },
      { path, text: noteText(stored), isNew: true },
    ],
  };
}

/** The new sidematter file of a note that another one replaces. */
function superseded(path: string, { note, fixed }: ReadNote, now: string): Change {
  const side = path + SIDEMATTER;
  const stuck = ["revision", "status", "updated", "updated_by"].filter((name) => fixed.has(name));
  if (stuck.length > 0) {
    throw refuse(
      "invalid",
      `${note.id}: ${stuck.map((name) => `memory.${name}`).join(", ")} is in the note ` +
        `itself, which never changes: a person must move it to ${basename(side)}`,
    );
  }
  requireInside(path);
  requireInside(side);
  const changed: Note = {
    ...note,
    status: "superseded",
    revision: note.revision + 1,
    updated: now,
    updated_by: "agent",
  };
  try {
    return { path: side, text: withAttributes(readOr(side, ""), changed), isNew: false };
  } catch (error) {
    // `TypeError`: the file is not UTF-8.
    if (!(error instanceof LayoutError || error instanceof TypeError)) throw error;
    throw refuse("invalid", `${basename(side)} cannot be changed: ${error.message}`);
  }
}

/** The documents of the pages in the origin of a note, each after its hash. */
function sourcesOf(pages: string, origin: string[]): string[] {
  const found = origin.flatMap((item) => {
    const given = parse(item);
    if (!given?.locator.startsWith("file://")) return [];
    let steps = given.path;
    // A section, as in `file://faq.md#refunds`, stands for its document.
    const whole = steps.split("#")[0]!;
    if (whole !== "" && !whole.endsWith("/") && !existsSync(join(pages, steps))) steps = whole;
    const path = real(join(pages, steps));
    if (!isInside(path, pages) || !isFile(path)) return [];
    try {
      // The same for the line ends of Windows and of Unix.
      const content = readFileSync(path).toString("latin1").replaceAll("\r\n", "\n");
      const digest = createHash("sha256").update(content, "latin1").digest("hex");
      return [`${digest.slice(0, 8)} file://${steps}`];
    } catch {
      return [];
    }
  });
  return [...new Set(found)];
}

/** Writes every file, or none. */
function writeFiles(changes: Change[]): void {
  const done: { path: string; before: Buffer | undefined }[] = [];
  try {
    for (const { path, text, isNew } of changes) {
      mkdirSync(dirname(path), { recursive: true });
      const held = existsSync(path);
      if (isNew && held) throw new Error(`${path} was created meanwhile`);
      done.push({ path, before: held ? readFileSync(path) : undefined });
      replaceFile(path, text);
    }
  } catch (error) {
    for (const { path, before } of done.reverse()) {
      try {
        if (before === undefined) rmSync(path, { force: true });
        else writeFileSync(path, before);
      } catch {
        // The other files are still restored.
      }
    }
    throw error;
  }
}

// remember

export async function remember(
  base: Base,
  { notes, dry_run = false }: RememberArguments,
): Promise<RememberAnswer> {
  const { settings } = base;
  if (!memoryOf(settings).write) {
    throw refuse(
      "read-only",
      "writing notes is off: the owner of the knowledge base can set " +
        "`memory.write: true` in the manifest",
    );
  }
  const ready = wellFormed(notes);
  // Before any file: a note that nobody can find would be a surprise.
  const embedder = await base.embedder();
  const results = await withRights(settings, async () => {
    const free = await takeLock(settings.work, settings.lockTimeout);
    try {
      await prepare(settings, embedder);
      const { results, changes } = planned(ready, new Shelf(settings), settings, dry_run);
      if (!dry_run) {
        writeFiles(changes);
        await index(results, changes, embedder, settings);
      }
      return results;
    } finally {
      free();
    }
  });
  const compared = await compareNotes(results, embedder, settings).catch((error: unknown) => {
    // The notes are written by then: an error would make an agent write them again.
    if (dry_run) throw error;
    return undefined;
  });
  const answer: RememberAnswer = {
    written: results.some(({ outcome }) => outcome === "written"),
    notes: results.map(({ note, outcome, reason }, place) => ({
      id: note.id,
      ...(note.version !== "" && { version: note.version }),
      outcome,
      searchable: outcome === "exists" ? reason === "" : !dry_run && reason === "",
      ...(reason !== "" && { reason }),
      ...compared?.[place],
    })),
  };
  if (results.some(({ reason }) => reason !== "")) {
    answer.next = "call `index`: `recall` does not see these changes yet";
  }
  return answer;
}

/** The first note can come before the first document. A newer file is refused. */
async function prepare(settings: Settings, embedder: Embedder): Promise<void> {
  const { database: path, lockTimeout } = settings;
  if (!existsSync(path)) return createFile(path, embedder.dimensions, lockTimeout);
  let database: Database;
  try {
    database = await openFile(path, "read", lockTimeout);
  } catch (error) {
    // The note is kept, and its answer says that it is not searchable yet.
    if (error instanceof KnowledgeBaseError && error.code === "busy") return;
    throw error;
  }
  let empty = false;
  try {
    await examine(database);
  } catch (error) {
    empty = error instanceof KnowledgeBaseError && error.code === "empty";
    if (!empty) throw error;
  } finally {
    await database.close();
  }
  if (empty) await createFile(path, embedder.dimensions, lockTimeout);
}

/** Puts the notes in the index. They are in their files, whatever happens here. */
async function index(
  results: Result[],
  changes: Change[],
  embedder: Embedder,
  settings: Settings,
): Promise<void> {
  const { pages, database: path, lockTimeout } = settings;
  const paths = new Set([
    ...changes.map((change) => change.path.replace(SIDEMATTER, "")),
    ...results.map(({ note }) => join(pages, note.locator.replace("file://", ""))),
  ]);
  let reason = "";
  try {
    const rows = [...paths].sort(compare).map((one) => rowOf(one, pages));
    for (const result of results) {
      result.note = rows.find(({ note }) => note.locator === result.note.locator)!.note;
    }
    const ours = rows.filter((row) => !needsPython(row, settings));
    const database = await openFile(path, "write", lockTimeout);
    try {
      await writeRows(database, ours, [], embedder, settings);
    } finally {
      await database.close();
    }
    if (ours.length < rows.length) throw new Error(laterInPython(rows, ours));
  } catch (error) {
    const [name, message] = error instanceof Error ? [error.name, error.message] : ["", error];
    reason = `the note is kept, and the next indexing will find it: ${name}: ${message}`;
  }
  for (const result of results) result.reason = reason;
}

export function laterInPython(rows: NoteRow[], ours: NoteRow[]): string {
  const left = rows.filter((row) => !ours.includes(row)).map(({ note }) => note.id);
  return `only the Python package reads the vocabulary that labels ${left.join(", ")}`;
}

/** Says that the memory cannot be written, and who can repair it. */
async function withRights<T>(settings: Settings, steps: () => Promise<T>): Promise<T> {
  try {
    return await steps();
  } catch (error) {
    if (error instanceof KnowledgeBaseError || !(error instanceof Error)) throw error;
    const { code = "", path = settings.work } = error as NodeJS.ErrnoException;
    const denied = ["EACCES", "EPERM", "EROFS"].includes(code);
    if (!denied && !/Permission denied|Access is denied/.test(error.message)) throw error;
    let place = path;
    // A file that could not be created does not exist: name its folder.
    while (!existsSync(place) && place !== dirname(place)) place = dirname(place);
    throw new KnowledgeBaseError(
      "read-only",
      `no note is written: ${place} cannot be written by the user who runs this program. ` +
        "Tell the person that the owner of this place must give that user the right to " +
        "write in it, or run the program as the owner",
      { cause: error },
    );
  }
}

// Comparing

const MIN_SIMILARITY = 0.5;
const MIN_LEAD = 0.05;
const SURE_SIMILARITY = 0.9;
const ROUNDING = 1e-6;

type Comparison = Required<Pick<RememberedNote, "close" | "close_tags">>;

/** For each note, those that resemble it, and its tags with another spelling. */
function compareNotes(
  results: Result[],
  embedder: Embedder,
  settings: Settings,
): Promise<Comparison[]> {
  const { database: path, lockTimeout } = settings;
  return openFile(path, "read", lockTimeout).then(async (database) => {
    try {
      const held = await notesWhere(database, memoryOf(settings).prefix, "true", [], "ORDER BY chunk_id");
      const places = new Map(held.map(({ note }, place) => [note.locator, place]));
      const notes = results.map(({ note }) => note);
      const ids = new Set(notes.map(({ id }) => id));
      const known = new Set(
        held
          .filter(({ note }) => note.status === "active" && !ids.has(note.id))
          .flatMap(({ note }) => note.tags),
      );
      for (const note of notes) {
        if (places.has(note.locator)) continue;
        requireModel(path, await examine(database), embedder);
        places.set(note.locator, held.length);
        held.push({ note, embedding: await embedNote(database, note, embedder, settings) });
      }
      const every = new Set([...known, ...notes.flatMap(({ tags }) => tags)]);
      const near = closeTo(notes, held, places);
      return notes.map(({ tags }, place) => ({
        close: near[place]!,
        close_tags: Object.fromEntries(
          tags
            .filter((tag) => !known.has(tag))
            .map((tag) => [tag, closeTags(tag, every)] as const)
            .filter(([, others]) => others.length > 0),
        ),
      }));
    } finally {
      await database.close();
    }
  });
}

function unit(vector: readonly number[]): number[] {
  const norm = Math.sqrt(dot(vector, vector)) || 1;
  return vector.map((value) => value / norm);
}

function dot(a: readonly number[], b: readonly number[]): number {
  let sum = 0;
  for (let at = 0; at < a.length; at++) sum += a[at]! * b[at]!;
  return sum;
}

function closeTo(
  notes: Note[],
  held: { note: Note; embedding: number[] }[],
  places: Map<string, number>,
): CloseNote[][] {
  const vectors = held.map(({ embedding }) => unit(embedding));
  const gone = new Set(notes.flatMap(({ links }) => links.supersedes ?? []));
  const active = new Set(
    held.flatMap(({ note }, place) =>
      note.status === "active" && !gone.has(note.id) ? [place] : [],
    ),
  );
  const similarities = (one: number) => vectors.map((vector) => dot(vector, vectors[one]!));
  /** Almost the same, or each one the nearest of the other, far before the next one. */
  const isDuplicate = (one: number, ofOne: number[], other: number): boolean => {
    if (!active.has(one) || !active.has(other)) return false;
    const similarity = ofOne[other]! + ROUNDING;
    if (similarity >= SURE_SIMILARITY) return true;
    if (similarity < MIN_SIMILARITY) return false;
    const ofOther = similarities(other);
    let following = -1;
    for (const place of active) {
      if (place === one || place === other) continue;
      following = Math.max(following, ofOne[place]!, ofOther[place]!);
    }
    return similarity - following >= MIN_LEAD;
  };
  return notes.map((note) => {
    const own = places.get(note.locator)!;
    const similar = similarities(own);
    const closer = (a: number, b: number) => similar[b]! - similar[a]!;
    return held
      .map((_, place) => place)
      .filter((place) => place !== own && !note.links.supersedes?.includes(held[place]!.note.id))
      .sort((a, b) => Number(active.has(b)) - Number(active.has(a)) || closer(a, b))
      .slice(0, MAX_CLOSE)
      .sort(closer)
      .map((place) => {
        const { id, title, context, status, version } = held[place]!.note;
        return {
          ...{ id, title, context, status, version },
          similarity: Number(similar[place]!.toFixed(2)),
          probable_duplicate: isDuplicate(own, similar, place),
        };
      });
  });
}

function singular(word: string): string {
  if (word.endsWith("ies")) return `${word.slice(0, -3)}y`;
  if (word.endsWith("ie")) return `${word.slice(0, -2)}y`;
  return word.length > 3 && /[^sui]s$/.test(word) ? word.slice(0, -1) : word;
}

/** What close tags have in common. */
function spelling(tag: string): string {
  const letters = tag
    .split("-")
    .map(singular)
    .join("-")
    // A sign between two digits counts: 1.2 is not 12.
    .replace(/(?<!\p{Nd})[^\p{L}\p{N}]+|[^\p{L}\p{N}]+(?!\p{Nd})/gu, "");
  // Without its signs, c++ would be c.
  return letters.length >= 3 ? letters : tag;
}

function closeTags(tag: string, others: Set<string>): string[] {
  return [...others]
    .filter((other) => other !== tag && spelling(other) === spelling(tag))
    .sort(compare);
}

// recall

/** The latest first. Notes written together have the same second. */
const LATEST = `ORDER BY json_extract_string(metadata, '$.memory.created') DESC,
  coalesce(json_extract_string(metadata, '$.memory.observed'),
           json_extract_string(metadata, '$.memory.created')) DESC,
  stamped_at DESC, chunk_id`;
const ID = "json_extract_string(metadata, '$.memory.id')";

export async function recall(
  base: Base,
  { query = "", ids = [], filters, top_k = 8 }: RecallArguments = {},
): Promise<RecallAnswer> {
  const { prefix } = memoryOf(base.settings);
  const asked = query.trim() !== "";
  if (ids.length > 0 && (asked || filters)) {
    throw refuse("invalid", "give `ids` alone, without `query` or `filters`");
  }
  if (ids.length > MAX_RECALLED) throw refuse("invalid", `give ${MAX_RECALLED} ids at most`);
  if (!(Number.isInteger(top_k) && top_k >= 1 && top_k <= MAX_RECALLED)) {
    throw refuse("invalid", `top_k must be a whole number from 1 to ${MAX_RECALLED}`);
  }
  if (ids.length > 0) {
    return base.reading(async (database) => {
      const { notes, unknown } = await byIds(database, prefix, [...new Set(ids)]);
      const answer = await shown(database, prefix, notes, false);
      return Object.keys(unknown).length > 0 ? { ...answer, unknown } : answer;
    });
  }
  // One more note than asked tells if others match.
  const limit = top_k + 1;
  const answered = async (database: Database, find: (wanted: Filter) => Promise<Note[]>) => {
    const vocabulary = await readVocabulary(database);
    if (filters !== undefined) compileFilter(filters, vocabulary);
    const notes = vocabulary.paths.has("$.memory.id") ? await find(wanted(filters)) : [];
    const answer = await shown(database, prefix, notes.slice(0, top_k), notes.length > top_k);
    if (notes.length === 0) {
      const narrowed = filters && Object.keys(filters).length > 0;
      answer.next = narrowed ? "no note matches these filters" : "there is no note yet";
    }
    return answer;
  };
  if (asked) {
    return base.searching((knowledge, database) =>
      answered(database, async (filter) => {
        const hits = await knowledge.search(query, { topK: limit, filter });
        const locators = hits.map(({ chunk }) => chunk.locator);
        const found = await notesWhere(database, prefix, `locator IN ${LISTED}`, [
          JSON.stringify(locators),
        ]);
        const held = new Map(found.map(({ note }) => [note.locator, note]));
        return locators.flatMap((locator) => held.get(locator) ?? []);
      }),
    );
  }
  return base.reading((database) =>
    answered(database, async (filter) => {
      const { text, params } = compileFilter(filter, await readVocabulary(database));
      const found = await notesWhere(database, prefix, text, params, `${LATEST} LIMIT ${limit}`);
      return found.map(({ note }) => note);
    }),
  );
}

/** The filter limited to the notes, and to the active ones unless it says which. */
function wanted(filters: Filter | undefined): Filter {
  const chosen = Object.keys(filters ?? {}).some((name) => bare(name) === "memory.status");
  return {
    "memory.id": { exists: true },
    ...(!chosen && { "memory.status": "active" }),
    ...filters,
  };
}

async function byIds(
  database: Database,
  prefix: string,
  ids: string[],
): Promise<{ notes: Note[]; unknown: Record<string, string> }> {
  const rows = await notesWhere(database, prefix, `${ID} IN ${LISTED}`, [JSON.stringify(ids)], LATEST);
  const held = new Map(rows.reverse().map(({ note }) => [note.id, note]));
  const missing = ids.filter((id) => !held.has(id));
  const known =
    missing.length > 0 ? await notesWhere(database, prefix, `${ID} IS NOT NULL`, []) : [];
  const names = known.map(({ note }) => note.id);
  return {
    notes: ids.flatMap((id) => held.get(id) ?? []),
    unknown: Object.fromEntries(missing.map((id) => [id, valid(id, names)])),
  };
}

/** The notes as an agent reads them, without what they do not have. */
async function shown(
  database: Database,
  prefix: string,
  notes: Note[],
  more: boolean,
): Promise<RecallAnswer> {
  const rows: Row[] =
    notes.length === 0
      ? []
      : await database.query(
          `SELECT DISTINCT a.value AS target,
                  regexp_extract(a.path, 'links\\.([a-z]+)', 1) AS type,
                  json_extract_string(c.metadata, '$.memory.id') AS source
           FROM chunk_attributes AS a JOIN chunks AS c USING (chunk_id)
           WHERE starts_with(a.path, '$.memory.links.') AND starts_with(c.locator, ?)
             AND a.value IN ${LISTED}
           ORDER BY ALL`,
          [prefix, JSON.stringify(notes.map(({ id }) => id))],
        );
  const linkedFrom = (id: string): Links => {
    const links: Record<string, string[]> = {};
    for (const row of rows.filter(({ target }) => target === id)) {
      (links[String(row["type"])] ??= []).push(String(row["source"]));
    }
    return links;
  };
  return {
    notes: notes.map((note) => ({
      id: note.id,
      version: note.version,
      title: note.title,
      text: note.text,
      kind: note.kind,
      keywords: note.keywords,
      tags: note.tags,
      context: note.context,
      status: note.status,
      created: note.created,
      updated: note.updated,
      updated_by: note.updated_by,
      ...(note.observed !== undefined && { observed: note.observed }),
      ...(note.origin.length > 0 && { origin: note.origin }),
      links: note.links,
      linked_from: linkedFrom(note.id),
      locator: note.locator,
    })),
    returned: notes.length,
    more,
  };
}

// index_notes

export interface IndexNotesAnswer {
  /** The notes that were read. */
  files: number;
  /** The documents under the memory folder whose file is gone. */
  removed: number;
  /** The files that are not notes, or that only Python can index, with the reason. */
  skipped?: Record<string, string>;
}

/** Puts in the index the notes that a person, or a git checkout, changed. */
export async function indexNotes(base: Base): Promise<IndexNotesAnswer> {
  const { settings } = base;
  const { folder, prefix } = memoryOf(settings);
  const { pages, database: path, lockTimeout } = settings;
  const embedder = await base.embedder();
  const free = await takeLock(settings.work, lockTimeout);
  try {
    await prepare(settings, embedder);
    const skipped: Record<string, string> = {};
    const rows: NoteRow[] = [];
    for (const file of markdownFiles(folder)) {
      const locator = `file://${posix(pages, file)}`;
      try {
        const row = rowOf(file, pages);
        if (needsPython(row, settings)) skipped[locator] = laterInPython([row], []);
        else rows.push(row);
      } catch (error) {
        if (!(error instanceof InvalidNoteError)) throw error;
        skipped[locator] = error.message;
      }
    }
    const database = await openFile(path, "write", lockTimeout);
    try {
      const stored = await database.query(
        "SELECT chunk_id, locator FROM chunks WHERE starts_with(locator, ?)",
        [prefix],
      );
      const gone = stored
        .filter((row) => !existsSync(join(pages, String(row["locator"]).replace("file://", ""))))
        .map((row) => String(row["chunk_id"]));
      await writeRows(database, rows, gone, embedder, settings);
      return {
        files: rows.length,
        removed: gone.length,
        ...(Object.keys(skipped).length > 0 && { skipped }),
      };
    } finally {
      await database.close();
    }
  } finally {
    free();
  }
}
