/** Files: whole or not at all, under names that lead where they say. */
import { randomUUID } from "node:crypto";
import {
  chmodSync,
  existsSync,
  type Dirent,
  lstatSync,
  readdirSync,
  readFileSync,
  realpathSync,
  renameSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { basename, dirname, join, relative, sep } from "node:path";

import { compare } from "./python.ts";

export const SIDEMATTER = ".sidematter.yaml";

const SIGNED = new TextDecoder("utf-8", { fatal: true });
const EXACT = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });

/** The path that the links lead to. What does not exist yet keeps its name. */
export function real(path: string): string {
  try {
    return realpathSync.native(path);
  } catch {
    const above = dirname(path);
    return above === path ? path : join(real(above), basename(path));
  }
}

export function isInside(path: string, folder: string): boolean {
  const steps = relative(folder, path);
  return steps === "" || !(steps === ".." || steps.startsWith(`..${sep}`) || steps.includes(":"));
}

/** A path relative to the pages, as a locator writes it on every system. */
export function posix(from: string, path: string): string {
  return relative(from, path).split(sep).join("/");
}

export function isFile(path: string): boolean {
  return statSync(path, { throwIfNoEntry: false })?.isFile() ?? false;
}

/** The text of a file, or a `TypeError` when it is not UTF-8. */
export function decode(bytes: Uint8Array, keepMark = false): string {
  return (keepMark ? EXACT : SIGNED).decode(bytes);
}

/** With the line ends of Unix. */
export function unix(text: string): string {
  return text.replace(/\r\n?/g, "\n");
}

/** The Markdown files of a folder and of those in it, without following a link. */
export function markdownFiles(folder: string): string[] {
  const found: string[] = [];
  const ahead = [folder];
  while (ahead.length > 0) {
    const at = ahead.pop()!;
    let entries: Dirent[];
    try {
      entries = readdirSync(at, { withFileTypes: true });
    } catch {
      continue;
    }
    for (const entry of entries) {
      const path = join(at, entry.name);
      if (entry.isDirectory()) ahead.push(path);
      else if (isMarkdown(path) && isFile(path)) found.push(path);
    }
  }
  return found.sort(comparePaths);
}

export function isMarkdown(path: string): boolean {
  return /[^/\\]\.(?:md|markdown)$/i.test(path);
}

/** By folder, then by name, as Python sorts paths. */
function comparePaths(a: string, b: string): number {
  const [one, other] = [a.split(sep), b.split(sep)];
  for (let at = 0; at < Math.min(one.length, other.length); at++) {
    const order = compare(one[at]!, other[at]!);
    if (order !== 0) return order;
  }
  return one.length - other.length;
}

/** Replaces a file at once; a link keeps pointing to its file. */
export function replaceFile(path: string, text: string): void {
  const target = real(path);
  const draft = join(dirname(target), `.${basename(target)}.${randomUUID()}.tmp`);
  try {
    writeFileSync(draft, text, { flag: "wx" });
    const held = lstatSync(target, { throwIfNoEntry: false });
    if (held) chmodSync(draft, held.mode & 0o777);
    renameSync(draft, target);
  } catch (error) {
    rmSync(draft, { force: true });
    throw error;
  }
}

export function readOr(path: string, fallback: string): string {
  return existsSync(path) ? decode(readFileSync(path), true) : fallback;
}
