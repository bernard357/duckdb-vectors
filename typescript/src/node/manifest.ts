/**
 * The manifest of a knowledge base, `.duckdb-vectors.yaml`, as Python reads it.
 *
 * Only what the Node entry needs is checked. The environment wins over the file.
 */
import { existsSync, readFileSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { basename, dirname, join, resolve } from "node:path";

import { KnowledgeBaseError } from "../errors.ts";
import { decode, real } from "./files.ts";
import { isMapping, type Mapping, strip, text, type Value } from "./python.ts";
import { load } from "./yaml.ts";

export const MANIFEST_NAME = ".duckdb-vectors.yaml";
export const DEFAULT_MODEL = "minishlab/potion-multilingual-128M";

type Environment = Record<string, string | undefined>;

/** A `label: $.path` pair, embedded before or after each chunk. */
export interface Field {
  label: string;
  path: string;
}

export interface Settings {
  title: string;
  description: string | null;
  pages: string;
  database: string;
  work: string;
  /** As in the manifest: `local:minishlab/potion-multilingual-128M`. */
  embeddings: string;
  modelsFolder: string | undefined;
  topK: number;
  prefix: Field[];
  suffix: Field[];
  bm25: boolean;
  getMaxBytes: number;
  getHardMaxBytes: number;
  /** Seconds to wait for another program. */
  lockTimeout: number;
  /** Whether a scheme of concepts or topics can change the labels of a note. */
  vocabulary: boolean;
  memory: Memory | undefined;
}

export interface Memory {
  folder: string;
  /** How the locator of a note starts, such as `file://memory/`. */
  prefix: string;
  write: boolean;
}

/** The sections of the manifest: a wrong name is refused, as in Python. */
const KEYS = new Set([
  ...["version", "title", "description", "pages", "recursive", "database", "work"],
  ...["top_k", "get_max_bytes", "get_hard_max_bytes", "embeddings", "prefix", "suffix"],
  ...["bm25", "chunking", "indexing", "annotation", "skos", "topics", "mcp", "memory"],
  ...["prompts", "batch"],
]);

/** The manifest of a folder, or of the nearest folder above it that has one. */
export function findManifest(start?: string, env: Environment = process.env): string {
  const given = start ?? env["DUCKDB_VECTORS_MANIFEST"];
  if (given) {
    const path = resolve(expand(given));
    const file = isFolder(path) ? join(path, MANIFEST_NAME) : path;
    if (!existsSync(file)) throw refuse(`${file}: manifest not found`);
    return real(file);
  }
  for (let folder = process.cwd(); ; folder = dirname(folder)) {
    const file = join(folder, MANIFEST_NAME);
    if (existsSync(file)) return real(file);
    if (folder === dirname(folder)) {
      throw refuse(`no ${MANIFEST_NAME} in ${process.cwd()}, nor in a folder above it`);
    }
  }
}

export function readSettings(file: string, env: Environment = process.env): Settings {
  let raw: Value;
  try {
    raw = load(decode(readFileSync(file))) ?? new Map();
  } catch (cause) {
    throw refuse(`${file}: not valid YAML: ${cause}`, cause);
  }
  if (!isMapping(raw)) throw refuse(`${file}: the manifest must be a mapping of keys`);
  const top = new Reader(file, substitute(raw, env) as Mapping, "");
  top.only(KEYS);
  const folder = dirname(file);
  const set = (...names: string[]) =>
    names.map((name) => env[`DUCKDB_VECTORS_${name}`]).find(Boolean);
  const path = (value: string) => real(resolve(folder, expand(value)));
  const number = (name: string, key: string, otherwise: number) => {
    const value = set(name);
    if (value === undefined) return top.count(key) ?? otherwise;
    if (/^\s*\d+\s*$/.test(value)) return Number(value);
    throw refuse(`DUCKDB_VECTORS_${name} is ${value}: use a whole number`);
  };

  const plain = top.values.get("embeddings");
  const embeddings = top.section("embeddings", typeof plain === "string");
  const model = typeof plain === "string" ? plain : embeddings.string("model");
  const pages = given(set("PAGES")) ?? path(top.string("pages") ?? ".");
  const bm25 = set("BM25");
  const schemes = [
    set("SKOS_SCHEME") ?? top.section("skos").string("scheme") ?? join(pages, ".skos.ttl"),
    set("TOPICS_SCHEME") ?? top.section("topics").string("scheme") ?? join(pages, ".topics.yaml"),
  ];
  const models = given(set("MODELS_FOLDER")) ?? embeddings.string("models_folder");
  return {
    title: strip(top.string("title") ?? "") || basename(pages),
    description: strip(top.string("description") ?? "") || null,
    pages,
    database: given(set("DATABASE", "DB_PATH")) ?? path(top.string("database") ?? "vectors.duckdb"),
    work: given(set("WORK")) ?? path(top.string("work") ?? ".duckdb-vectors"),
    embeddings: set("EMBEDDINGS", "BACKEND") ?? model ?? `local:${DEFAULT_MODEL}`,
    modelsFolder: models === undefined ? undefined : path(models),
    topK: number("TOP_K", "top_k", 20),
    prefix: fields(set("PREFIX_FIELDS")?.split(";") ?? top.section("prefix").strings("fields")),
    suffix: fields(set("SUFFIX_FIELDS")?.split(";") ?? top.section("suffix").strings("fields")),
    bm25:
      bm25 === undefined
        ? (top.boolean("bm25") ?? false)
        : /^\s*(?:1|true|yes|on)\s*$/i.test(bm25),
    getMaxBytes: number("GET_MAX_BYTES", "get_max_bytes", 64 * 1024),
    getHardMaxBytes: number("GET_HARD_MAX_BYTES", "get_hard_max_bytes", 1024 * 1024),
    lockTimeout: Number(set("LOCK_TIMEOUT") ?? 10),
    vocabulary: schemes.some((scheme) => existsSync(resolve(folder, expand(scheme)))),
    memory: readMemory(top, pages),
  };
}

function readMemory(top: Reader, pages: string): Memory | undefined {
  // An empty section has no value, and is not a memory.
  if ((top.values.get("memory") ?? null) === null) return undefined;
  const section = top.section("memory");
  section.only(new Set(["folder", "write"]));
  const given = strip(section.string("folder") ?? "memory").replaceAll("\\", "/");
  const steps = given.split("/").filter((step) => step !== "" && step !== ".");
  const outside = given.startsWith("/") || /^[a-z]:/i.test(given) || steps.includes("..");
  if (outside || steps.length === 0) {
    throw refuse(
      `${top.file}: memory.folder: must be a folder under the pages, such as 'memory', ` +
        "and not the pages themselves",
    );
  }
  const folder = join(pages, ...steps);
  if (real(folder) !== folder) {
    throw new KnowledgeBaseError("outside", leadsElsewhere(folder));
  }
  if (top.boolean("recursive") === false) {
    throw refuse(
      `the notes of ${folder} would not be found: \`recursive\` is off in the manifest. ` +
        "Change this rule, or `memory.folder`",
    );
  }
  return {
    folder,
    prefix: `file://${steps.join("/")}/`,
    write: section.boolean("write") ?? false,
  };
}

export function leadsElsewhere(path: string): string {
  return (
    `${path} leads to ${real(path)}: the memory writes only in its own folder, without ` +
    "symbolic links"
  );
}

/** The values of a section, each with the type that it must have. */
class Reader {
  readonly file: string;
  readonly values: Mapping;
  readonly #name: string;

  constructor(file: string, values: Mapping, name: string) {
    this.file = file;
    this.values = values;
    this.#name = name;
  }

  only(known: Set<string>): void {
    const unknown = [...this.values.keys()].filter((name) => !known.has(name));
    if (unknown.length > 0) {
      throw refuse(
        unknown.map((name) => `${this.#at(name)}: Extra inputs are not permitted`).join("\n"),
      );
    }
  }

  section(name: string, skipped = false): Reader {
    const value = this.values.get(name) ?? null;
    if (value === null || skipped) return new Reader(this.file, new Map(), name);
    if (!isMapping(value)) throw refuse(`${this.#at(name)}: must be a section`);
    return new Reader(this.file, value, name);
  }

  string(name: string): string | undefined {
    const value = this.values.get(name) ?? null;
    if (value === null) return undefined;
    if (typeof value === "string") return value;
    throw refuse(`${this.#at(name)}: must be a text`);
  }

  strings(name: string): string[] {
    const value = this.values.get(name) ?? [];
    if (Array.isArray(value) && value.every((item) => typeof item === "string")) {
      return value as string[];
    }
    throw refuse(`${this.#at(name)}: must be a list of texts`);
  }

  count(name: string): number | undefined {
    const value = this.values.get(name);
    if (value === undefined) return undefined;
    if (typeof value === "number" && value >= 1) return value;
    throw refuse(`${this.#at(name)}: must be a whole number from 1`);
  }

  boolean(name: string): boolean | undefined {
    const value = this.values.get(name);
    if (value === undefined || typeof value === "boolean") return value;
    // A variable of the environment gives a text.
    if (/^(?:true|yes|on|1)$/i.test(text(value))) return true;
    if (/^(?:false|no|off|0)$/i.test(text(value))) return false;
    throw refuse(`${this.#at(name)}: must be true or false`);
  }

  #at(name: string): string {
    return `${this.file}: ${this.#name}${this.#name && "."}${name}`;
  }
}

/** `${VAR}` and `${VAR:-default}`; `$${` writes a literal `${`. */
function substitute(value: Value, env: Environment): Value {
  if (Array.isArray(value)) return value.map((item) => substitute(item, env));
  if (isMapping(value)) {
    return new Map([...value].map(([key, item]) => [key, substitute(item, env)]));
  }
  if (typeof value !== "string") return value;
  return value.replace(
    /\$\$\{|\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}/g,
    (whole, name?: string, otherwise?: string) =>
      name === undefined ? "${" : (env[name] ?? otherwise ?? whole),
  );
}

function fields(specs: string[]): Field[] {
  return specs
    .filter((spec) => strip(spec) !== "")
    .map((spec) => {
      const at = spec.indexOf(":");
      const [label, path] = [strip(spec.slice(0, at)), strip(spec.slice(at + 1))];
      if (at < 0 || label === "" || !path.startsWith("$")) {
        throw refuse(
          `Invalid tag field '${spec}': expected 'label: $.path', for example ` +
            "'product: $.product.name'.",
        );
      }
      return { label, path };
    });
}

/** A path of the environment is relative to the current folder. */
function given(path: string | undefined): string | undefined {
  return path === undefined ? undefined : real(resolve(expand(path)));
}

function expand(path: string): string {
  return path === "~" || path.startsWith("~/") ? join(homedir(), path.slice(1)) : path;
}

function isFolder(path: string): boolean {
  return statSync(path, { throwIfNoEntry: false })?.isDirectory() ?? false;
}

function refuse(message: string, cause?: unknown): KnowledgeBaseError {
  return new KnowledgeBaseError("manifest", message, { cause });
}
