/**
 * The form of a note: its rules, its files, its id, its version.
 *
 * A port of `notes.py`, with the same messages. A note is a Markdown file, written
 * once, and a sidematter file beside it, whose attributes can be corrected.
 */
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

import { moment } from "../filters.ts";
import { decode, isFile, SIDEMATTER, unix } from "./files.ts";
import {
  casefold,
  dumps,
  Float,
  isMapping,
  jsonNative,
  length,
  type Mapping,
  mapping,
  Moment,
  repr,
  SPACES,
  strip,
  text as show,
  type Value,
  words,
} from "./python.ts";
import { dump, isWritten, LayoutError, load, loadMapping, setBlock } from "./yaml.ts";

export const KINDS = ["episodic", "semantic", "procedural"] as const;
export const STATUSES = ["active", "superseded", "retired"] as const;
export const LINK_TYPES = [
  "related",
  "supports",
  "refines",
  "contradicts",
  "supersedes",
] as const;

export type Kind = (typeof KINDS)[number];
export type Status = (typeof STATUSES)[number];
export type LinkType = (typeof LINK_TYPES)[number];
export type Links = Partial<Record<LinkType, string[]>>;

/** A note to write, with the names of the MCP tool `remember`. */
export interface NoteIn {
  /** One idea, in 300 words at most. */
  text: string;
  title: string;
  kind: Kind;
  /** 3 to 7. */
  keywords: string[];
  /** 1 to 5. */
  tags: string[];
  /** One sentence that says what the note is about. */
  context: string;
  /** A date such as 2026-12-27, or a time with its zone. */
  observed?: string;
  /** Where it comes from: the locators of documents, a session, an address. */
  origin?: string[];
  /** The ids of other notes. `supersedes` replaces them. */
  links?: Links;
}

/** A note as its files have it. The times are in UTC. */
export interface Note {
  id: string;
  version: string;
  title: string;
  text: string;
  kind: Kind;
  keywords: string[];
  tags: string[];
  context: string;
  status: Status;
  created: string;
  updated: string;
  updated_by: "agent" | "person";
  revision: number;
  observed: string | undefined;
  origin: string[];
  /** The hash of each document of `origin`, before its locator. */
  sources: string[];
  links: Links;
  locator: string;
}

/** A note read from its files, with what the index stores beside it. */
export interface ReadNote {
  note: Note;
  metadata: Mapping;
  /** The attributes that a person put in the note itself: they cannot change. */
  fixed: Set<string>;
}

/** A file that is not a note, with every reason. */
export class InvalidNoteError extends Error {}

const MAX_WORDS = 300;
/** For the languages without spaces, whose words cannot be counted. */
const MAX_CHARACTERS = 2400;
const MAX_TITLE = 100;
const MAX_KEYWORD = 60;
const MAX_CONTEXT = 300;
const MAX_SLUG = 60;

/** What can be corrected in a note, in the order of the file. */
const CORRECTABLE = new Set([
  ...["keywords", "tags", "context", "links", "sources", "status"],
  ...["revision", "updated", "updated_by"],
]);

// The rules

export function plain(text: string): string {
  return strip(unix(text));
}

/** Without blanks and repetitions, whatever their case. */
function unique(items: string[]): string[] {
  const kept = new Map<string, string>();
  for (const item of items.map(strip)) {
    if (item !== "" && !kept.has(casefold(item))) kept.set(casefold(item), item);
  }
  return [...kept.values()];
}

const SEPARATORS = new RegExp(`[${SPACES}_,;-]+`, "g");

function cleanTags(tags: string[]): string[] {
  return unique(
    tags.map((tag) =>
      tag.normalize("NFC").toLowerCase().replace(SEPARATORS, "-").replace(/^-|-$/g, ""),
    ),
  );
}

const UNPRINTABLE = /(?![\n\t])\p{Cc}|\p{Cs}/u;

function lineProblem(name: string, value: string, limit: number): string[] {
  if (value === "") return [`${name}: is empty; write 1 to ${limit} characters`];
  if (/[\n\u2028\u2029]/.test(value) || UNPRINTABLE.test(value)) {
    return [`${name}: must be one line, without control characters`];
  }
  const count = length(value);
  if (count <= limit) return [];
  return [`${name}: has ${count} characters; write at most ${limit} characters`];
}

function textProblem(text: string): string[] {
  if (text === "") return ["text: is empty; write 1 to 300 words"];
  if (UNPRINTABLE.test(text)) return ["text: has a control character; remove it"];
  const [spoken, count] = [words(text).length, length(text)];
  const idea = "or one note for each idea";
  if (spoken > MAX_WORDS) {
    return [`text: has ${spoken} words; write at most ${MAX_WORDS} words, ${idea}`];
  }
  if (count <= MAX_CHARACTERS) return [];
  return [
    `text: has ${count} characters; write at most ${MAX_CHARACTERS} characters, ${idea}`,
  ];
}

function countProblem(name: string, items: string[], low: number, high: number): string[] {
  if (low <= items.length && items.length <= high) return [];
  return [`${name}: has ${items.length}; give ${low} to ${high} ${name}, all different`];
}

/** A note in the form that is stored. */
export interface CleanNote extends Required<Omit<NoteIn, "observed">> {
  observed: string | undefined;
}

/** The note in the form that is stored, and every problem to correct. */
export function cleaned(given: NoteIn): { note: CleanNote; problems: string[] } {
  const note: CleanNote = {
    text: plain(given.text),
    title: strip(given.title),
    kind: given.kind,
    keywords: unique(given.keywords),
    tags: cleanTags(given.tags),
    context: strip(given.context),
    observed: undefined,
    origin: unique(given.origin ?? []),
    links: cleanLinks(given.links ?? {}),
  };
  const problems: string[] = [];
  const observed = strip(given.observed ?? "");
  let zone: string[] = [];
  if (observed !== "") {
    note.observed = parseTime(observed);
    if (note.observed === undefined) {
      problems.push(
        `observed: is ${repr(given.observed!)}; use a date such as 2026-12-27, or a ` +
          "time such as 2026-12-27T14:12:00Z",
      );
    } else if (observed.length !== 10 && !/.[T ].*(?:Z|[+-]\d\d(?::?\d\d)?)$/.test(observed)) {
      zone = ["observed: has no time zone; add one, or give a date alone"];
    }
  }
  problems.push(...textProblem(note.text), ...lineProblem("title", note.title, MAX_TITLE));
  if (!KINDS.includes(note.kind)) {
    problems.push(`kind: is ${repr(note.kind)}; use episodic, semantic or procedural`);
  }
  problems.push(
    ...countProblem("keywords", note.keywords, 3, 7),
    ...note.keywords.flatMap((item) => lineProblem("keywords", item, MAX_KEYWORD)),
    ...countProblem("tags", note.tags, 1, 5),
    ...note.tags.flatMap((item) => lineProblem("tags", item, MAX_KEYWORD)),
    ...lineProblem("context", note.context, MAX_CONTEXT),
    ...zone,
    ...note.origin.flatMap((item) => lineProblem("origin", item, MAX_CONTEXT)),
  );
  return { note, problems };
}

/** The types that have a target, in their order, without repetition. */
function cleanLinks(links: Links): Links {
  const kept = LINK_TYPES.map((name) => [name, [...new Set(links[name])]] as const);
  return Object.fromEntries(kept.filter(([, ids]) => ids.length > 0));
}

export function targets(links: Links): string[] {
  return [...new Set(LINK_TYPES.flatMap((name) => links[name] ?? []))];
}

// The id and the version

/** The id of a new note: its date and its title, and a number if needed. */
export function newId(created: string, title: string, taken: Set<string>): string {
  const letters = title
    .replaceAll("\u2019", "'")
    .normalize("NFKD")
    .replace(/[^\0-\x7f]/g, "")
    .toLowerCase();
  const slug = letters.replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  const short = slug.slice(0, MAX_SLUG).replace(/-+$/, "") || "note";
  const base = `${created.slice(0, 10).replaceAll("-", "")}-${short}`;
  let found = base;
  for (let number = 2; taken.has(found); number++) found = `${base}-${number}`;
  return found;
}

function versionOf(title: string, text: string, memory: Mapping): string {
  const content = dumps([title, text, memory], { sorted: true, ascii: false });
  const digest = createHash("sha256").update(content).digest("hex");
  return `${show(memory.get("revision") ?? null)}-${digest.slice(0, 8)}`;
}

// The files

/** A time in UTC such as `2026-12-27T14:12:00Z`, or a date alone. */
function parseTime(value: Value | undefined): string | undefined {
  const given =
    value instanceof Moment ? value.text() : typeof value === "string" ? strip(value) : "";
  const found = moment(given);
  if (found === undefined) return undefined;
  if (given.length === 10) return given.includes("-") ? given : undefined;
  return `${found.slice(0, 19).replace(" ", "T")}Z`;
}

/** As `parseTime`; a date alone is its first moment. */
function parseMoment(value: Value | undefined): string | undefined {
  const found = parseTime(value);
  return found?.length === 10 ? `${found}T00:00:00Z` : found;
}

/** The content of the Markdown file of a note. */
export function noteText(note: Note): string {
  const memory = mapping({
    id: note.id,
    kind: note.kind,
    created: note.created,
    observed: note.observed,
    origin: note.origin.length > 0 ? note.origin : undefined,
  });
  return `---\n${dump(mapping({ title: note.title, memory }))}---\n\n${note.text}\n`;
}

function attributes(note: Note): Mapping {
  const links = mapping(note.links);
  return mapping({
    keywords: note.keywords,
    tags: note.tags,
    context: note.context,
    links: links.size > 0 ? links : undefined,
    sources: note.sources.length > 0 ? note.sources : undefined,
    status: note.status,
    revision: note.revision,
    updated: note.updated,
    updated_by: note.updated_by,
  });
}

/**
 * The text of a sidematter file with the attributes of a note in it. The other
 * keys, and the comments outside of `memory`, stay as they are. A layout that does
 * not allow it is a `LayoutError`.
 */
export function withAttributes(sidematter: string, note: Note): string {
  const held = loadMapping(sidematter).get("memory");
  const value = attributes(note);
  if (isMapping(held) && !isWritten(held)) {
    throw new LayoutError("the layout of the file does not allow a safe change");
  }
  for (const [key, item] of isMapping(held) ? held : []) {
    if (!CORRECTABLE.has(key)) value.set(key, item);
  }
  return setBlock(sidematter, "memory", value);
}

const FRONT = /^---\n(.*?\n)?---\n/s;

export function splitFrontMatter(text: string): [front: string, body: string] {
  const found = FRONT.exec(text);
  return found ? [found[1] ?? "", text.slice(found[0].length)] : ["", text];
}

/** The sidematter of a document, empty when it is missing or does not parse. */
export function readSidematter(path: string): Mapping {
  const side = path + SIDEMATTER;
  if (!isFile(side)) return new Map();
  try {
    const held = load(decode(readFileSync(side)));
    return isMapping(held) ? held : new Map();
  } catch {
    return new Map();
  }
}

/** The values of the document win over those of its sidematter. */
function merge(native: Mapping, sidematter: Mapping): Mapping {
  const merged: Mapping = new Map(native);
  for (const [key, value] of sidematter) {
    const held = merged.get(key);
    if (!merged.has(key)) merged.set(key, value);
    else if (isMapping(held) && isMapping(value)) merged.set(key, merge(held, value));
  }
  return merged;
}

/** The texts of a list, or of one value that a person wrote. */
function strings(value: Value | undefined): string[] {
  return (Array.isArray(value) ? value : [value])
    .filter((item) => item instanceof Float || /^(?:string|number|bigint|boolean)$/.test(typeof item))
    .map((item) => show(item as Value));
}

function oneOf<T extends string>(value: Value | undefined, known: readonly T[]): T | undefined {
  return known.find((one) => one === value);
}

function isRevision(value: Value | undefined): value is number {
  return typeof value === "number" && value >= 1;
}

/** The note of a file and of its sidematter, or an `InvalidNoteError`. */
export function readNote(path: string, locator = ""): ReadNote {
  const bytes = readFileSync(path);
  let content: string;
  try {
    content = unix(decode(bytes));
  } catch {
    throw new InvalidNoteError("the file is not UTF-8 text");
  }
  const [front, body] = splitFrontMatter(content);
  let native: Value;
  try {
    native = load(front);
  } catch {
    throw new InvalidNoteError("the front matter does not parse");
  }
  if (!isMapping(native)) native = new Map();
  const side = readSidematter(path);
  // The labels that people assign are not metadata.
  if (isMapping(side.get("assigned"))) side.delete("assigned");
  const merged = merge(native, side);
  const held = merged.get("memory");
  const memory: Mapping = isMapping(held) ? held : new Map();

  const id = memory.get("id");
  const [kind, status] = [
    oneOf(memory.get("kind"), KINDS),
    oneOf(memory.get("status"), STATUSES),
  ];
  const created = parseMoment(memory.get("created"));
  const text = plain(body);
  const named = typeof id === "string" && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id);
  const problems = [
    !named && "memory.id: lower case letters, digits and hyphens are needed",
    !kind && `memory.kind: use ${KINDS.join(", ")}`,
    !status && `memory.status: use ${STATUSES.join(", ")}`,
    !created && "memory.created: a date is needed, such as 2026-12-27",
    !text && "text: is empty",
  ].filter(Boolean);
  if (!named || !kind || !status || !created || !text) {
    throw new InvalidNoteError(problems.join("; "));
  }

  const [given, context, revision] = [
    merged.get("title"),
    memory.get("context"),
    memory.get("revision"),
  ];
  const links = memory.get("links");
  const note: Note = {
    id,
    version: "",
    title: strip(given ? show(given) : "") || id,
    text,
    kind,
    keywords: unique(strings(memory.get("keywords") ?? [])),
    tags: cleanTags(strings(memory.get("tags") ?? [])),
    context: typeof context === "string" ? words(context).join(" ") : "",
    status,
    created,
    updated: parseMoment(memory.get("updated")) ?? created,
    updated_by: oneOf(memory.get("updated_by"), ["agent", "person"]) ?? "person",
    revision: isRevision(revision) ? revision : 1,
    observed: parseTime(memory.get("observed")),
    origin: unique(strings(memory.get("origin") ?? [])),
    sources: strings(memory.get("sources") ?? []),
    links: isMapping(links)
      ? cleanLinks(
          Object.fromEntries(LINK_TYPES.map((name) => [name, strings(links.get(name) || [])])),
        )
      : {},
    locator,
  };
  const known: Mapping = new Map([
    ...mapping({
      id,
      kind,
      created,
      observed: note.observed,
      origin: note.origin.length > 0 ? note.origin : undefined,
    }),
    ...attributes(note),
  ]);
  const replaced = ["observed", "origin", "links", "sources"];
  for (const [key, value] of memory) {
    if (!known.has(key) && !replaced.includes(key)) known.set(key, value);
  }
  merged.set("title", note.title).set("memory", known);
  const metadata = jsonNative(merged) as Mapping;
  note.version = versionOf(note.title, text, metadata.get("memory") as Mapping);
  const own = native.get("memory");
  const inNote = isMapping(own) ? [...own.keys()] : [];
  const fixed = new Set(inNote.filter((name) => CORRECTABLE.has(name)));
  return { note, metadata, fixed };
}

/** The metadata of a note that has no file yet, to embed it as the others. */
export function noteMetadata(note: Note): Mapping {
  const { id, kind, created } = note;
  const memory: Mapping = new Map([...mapping({ id, kind, created }), ...attributes(note)]);
  return mapping({ title: note.title, memory });
}

/** The note of a row of the index, or nothing when the row is not a note. */
export function noteFromRow(
  text: string,
  title: string,
  metadata: Value,
  locator: string,
): Note | undefined {
  const memory = isMapping(metadata) ? metadata.get("memory") : undefined;
  if (!isMapping(memory)) return undefined;
  const [id, revision] = [memory.get("id"), memory.get("revision")];
  const kind = oneOf(memory.get("kind"), KINDS);
  const status = oneOf(memory.get("status"), STATUSES);
  if (typeof id !== "string" || !kind || !status || typeof revision !== "number") {
    return undefined;
  }
  const links = memory.get("links");
  const created = parseMoment(memory.get("created")) ?? "";
  return {
    id,
    version: versionOf(title, text, memory),
    title,
    text,
    kind,
    keywords: strings(memory.get("keywords") ?? []),
    tags: strings(memory.get("tags") ?? []),
    context: show(memory.get("context") ?? ""),
    status,
    created,
    updated: parseMoment(memory.get("updated")) ?? created,
    updated_by: memory.get("updated_by") === "agent" ? "agent" : "person",
    revision,
    observed: parseTime(memory.get("observed")),
    origin: strings(memory.get("origin") ?? []),
    sources: strings(memory.get("sources") ?? []),
    links: isMapping(links)
      ? cleanLinks(
          Object.fromEntries(LINK_TYPES.map((name) => [name, strings(links.get(name) ?? [])])),
        )
      : {},
    locator,
  };
}
