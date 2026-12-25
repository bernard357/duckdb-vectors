/** The slugs of the documents, and the references to their passages. */
import { closest } from "./closest.ts";
import { KnowledgeBaseError } from "./errors.ts";
import { localPath } from "./locator.ts";
import { splitLines } from "./reading.ts";

const FALLBACK = "chunk";
const HASH_LENGTHS = [4, 6, 8, 12, 16, 32, 64];
/** After its document, a storage id has `:position`, or `#p<page>:<position>`. */
const CHUNK_SUFFIX = /^(?::-?\d+|#p\d+:\d+)$/;
// To locate a passage: how many of its first words are compared, how many of
// them can start the search, and how many words of markup may be between two.
const COMPARED = 40;
const ANCHORS = 12;
const GAP = 12;

/** The path of a locator in lower case, without its suffix, joined with `-`. */
export function slugify(locator: string): string {
  // Python reads the path first: `a/./b/` is `a/b`.
  const parts = localPath(locator)
    .split("/")
    .filter((part) => part !== "" && part !== ".");
  const name = parts.pop() ?? "";
  const dot = name.lastIndexOf(".");
  // `.env` has no suffix, and neither has `name.`: only `name.md` has one.
  parts.push(dot > 0 && dot < name.length - 1 ? name.slice(0, dot) : name);
  const slug = parts
    .join("/")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return slug || FALLBACK;
}

/** Gives each locator its slug, with a short hash when several share one. */
export async function slugRegistry(
  locators: readonly string[],
): Promise<Map<string, string>> {
  const slugs = new Map(locators.map((locator) => [locator, slugify(locator)]));
  const counts = new Map<string, number>();
  for (const slug of slugs.values()) counts.set(slug, (counts.get(slug) ?? 0) + 1);
  const hashes = new Map<string, string>();
  for (const [locator, slug] of slugs) {
    if (counts.get(slug)! > 1) hashes.set(locator, await sha256(locator));
  }
  for (const length of HASH_LENGTHS) {
    const registry = new Map(
      [...slugs].map(([locator, slug]) => {
        const hash = hashes.get(locator)?.slice(0, length);
        return [locator, hash === undefined ? slug : `${slug}-${hash}`];
      }),
    );
    if (new Set(registry.values()).size === registry.size) return registry;
  }
  throw new Error("two locators have the same SHA-256");
}

async function sha256(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}

/** What to cite: the number of a passage in its document, from 1. */
export function fragmentOf(slug: string, number: number): string {
  return `${slug}#${number}`;
}

/** A document, and where to start: a storage id, or the number of a passage. */
export interface Reference {
  locator: string;
  chunkId?: string;
  number?: number;
}

/** Finds what a reference names: a storage id, a fragment, a locator or a slug. */
export function resolveReference(
  reference: string,
  slugs: ReadonlyMap<string, string>,
): Reference {
  const value = reference.trim();
  if (!value) throw wrong("The reference is empty: give a slug or a locator.");

  // The longest document first: the name of one can start the name of another.
  const known = [...slugs.keys()].sort((a, b) => b.length - a.length);
  for (const locator of known) {
    for (const prefix of [locator, localPath(locator)]) {
      const isId =
        value.startsWith(prefix) && CHUNK_SUFFIX.test(value.slice(prefix.length));
      if (isId) return { locator, chunkId: value };
    }
  }

  const bySlug = new Map([...slugs].map(([locator, slug]) => [slug, locator]));
  const fragment = /^(.+)#(\d+)$/.exec(value);
  const ofFragment = bySlug.get(fragment?.[1] ?? "");
  const samePath = known.filter((locator) => localPath(locator) === value);
  const matched = new Set<string>();
  if (ofFragment !== undefined) matched.add(ofFragment);
  if (slugs.has(value)) matched.add(value);
  else if (samePath.length === 1) matched.add(samePath[0]!);
  if (bySlug.has(value)) matched.add(bySlug.get(value)!);

  if (matched.size > 1) {
    const names = [...matched].sort().join(", ");
    throw wrong(`"${value}" names several documents, give one of these: ${names}`);
  }
  if (ofFragment !== undefined) {
    return { locator: ofFragment, number: Number(fragment![2]) };
  }
  const [locator] = matched;
  if (locator !== undefined) return { locator };

  let near = closest(value, bySlug.keys());
  if (near.length === 0) near = closest(value, known);
  const hint = near.length ? `. The nearest ones: ${near.join(", ")}` : "";
  throw wrong(`There is no document or passage "${value}"${hint}`);
}

export function wrong(message: string): KnowledgeBaseError {
  return new KnowledgeBaseError("reference", message);
}

/** The words of a text in lower case, without the addresses of its links. */
function wordsOf(text: string): string[] {
  const plain = text.replace(/\]\([^()\s]*\)/g, "] ").toLowerCase();
  return plain.match(/[\p{L}\p{N}]+/gu) ?? [];
}

/**
 * The line of the text where each passage starts, from 1, as Python finds it.
 *
 * The text of a passage has lost some markup, but its words are in the same
 * order: the place with the most of its first words wins. A passage starts after
 * the start of the previous one. When it is not found, it takes the line of the
 * previous one, so that a reading never starts too late.
 */
export function startLines(text: string, passages: readonly string[]): number[] {
  const words: string[] = [];
  const lines: number[] = [];
  for (const [index, line] of splitLines(text).entries()) {
    for (const word of wordsOf(line)) {
      words.push(word);
      lines.push(index + 1);
    }
  }
  const places = new Map<string, number[]>();
  for (const size of [1, 2, 3]) {
    for (let index = 0; index + size <= words.length; index++) {
      const run = words.slice(index, index + size).join(" ");
      const known = places.get(run);
      if (known) known.push(index);
      else places.set(run, [index]);
    }
  }

  const starts: number[] = [];
  let [cursor, end, current] = [0, 0, 1];
  for (const passage of passages) {
    const all = wordsOf(passage);
    const wanted = all.slice(0, COMPARED);
    let start: number | undefined;
    // Shorter runs, more frequent, only when the longer ones fail.
    for (const size of [3, 2, 1]) {
      start ??= locate(wanted, size, words, places, cursor, end);
    }
    if (start !== undefined) {
      current = lines[start]!;
      cursor = start + 1;
      end = start + all.length;
    }
    starts.push(current);
  }
  return starts;
}

/**
 * Where the wanted words start, from `cursor` on. Among equal places, one after
 * `end`, where the previous passage stops, is better, then the most compact, then
 * the first.
 */
function locate(
  wanted: readonly string[],
  size: number,
  words: readonly string[],
  places: ReadonlyMap<string, number[]>,
  cursor: number,
  end: number,
): number | undefined {
  let best: [number, number, number, number] | undefined;
  const anchors = Math.min(ANCHORS, wanted.length - size + 1);
  for (let offset = 0; offset < anchors; offset++) {
    const run = wanted.slice(offset, offset + size).join(" ");
    for (const position of places.get(run) ?? []) {
      if (position < cursor) continue;
      let start = position;
      let found = 0;
      for (let i = offset - 1; i >= 0; i--) {
        const from = Math.max(cursor, start - GAP);
        const at = words.slice(from, start).lastIndexOf(wanted[i]!);
        if (at < 0) continue;
        start = from + at;
        found++;
      }
      let last = position - 1;
      for (let i = offset; i < wanted.length; i++) {
        const at = words.slice(last + 1, last + 1 + GAP).indexOf(wanted[i]!);
        if (at < 0) continue;
        last += at + 1;
        found++;
      }
      const place: typeof best = [found, Number(start >= end), start - last, -start];
      if (!best || isBetter(place, best)) best = place;
      const perfect =
        best[0] === wanted.length && best[1] === 1 && best[2] === 1 - wanted.length;
      if (perfect) return -best[3];
    }
  }
  if (!best || best[0] * 2 < wanted.length) return undefined;
  return -best[3];
}

function isBetter(a: readonly number[], b: readonly number[]): boolean {
  const index = a.findIndex((value, i) => value !== b[i]);
  return index >= 0 && a[index]! > b[index]!;
}
