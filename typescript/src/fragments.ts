/** The slugs of the documents, which make the references of the passages. */
import { localPath } from "./locator.ts";

const FALLBACK = "chunk";
const HASH_LENGTHS = [4, 6, 8, 12, 16, 32, 64];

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
