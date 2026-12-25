// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import test from "node:test";

import {
  fragmentOf,
  resolveReference,
  slugify,
  slugRegistry,
  startLines,
} from "../src/fragments.ts";

/** As DuckDB gives them: a page has no such function without https. */
const hashed = (...locators: string[]) =>
  new Map(locators.map((locator) => [locator, hash("sha256", locator)]));

test("a slug is the path without its suffix [FR-009]", () => {
  assert.equal(slugify("file://faq/Billing Rules.md"), "faq-billing-rules");
  assert.equal(slugify("memory://skills/rotate-keys"), "skills-rotate-keys");
  assert.equal(slugify("file://notes.tar.gz"), "notes-tar");
  assert.equal(slugify("file://.env"), "env");
  // Python reads a path without its empty steps.
  assert.equal(slugify("a/./b.md/"), "a-b");
  assert.equal(slugify("file://été.md"), "t");
  assert.equal(slugify("file://日本.md"), "chunk");
});

test("two documents with one slug get a hash of their locator [FR-009]", () => {
  const registry = slugRegistry(
    hashed("file://a/b.md", "file://a-b.md", "file://c.md"),
  );
  // hashlib.sha256(b"file://a/b.md").hexdigest()[:4], and the same for a-b.md
  assert.deepEqual([...registry.values()], ["a-b-c02e", "a-b-9f4a", "c"]);
  assert.equal(fragmentOf(registry.get("file://c.md")!, 3), "c#3");
});

const slugs = slugRegistry(
  hashed(
    "file://faq/billing.md",
    "file://faq/billing.md:2",
    "file://guide.pdf",
    "memory://guide",
    "file://notes",
    "file://other/notes-1.md",
  ),
);

test("a reference is a locator, a path, a slug, a fragment or an id [FR-014]", () => {
  const billing = "file://faq/billing.md";
  const resolve = (reference: string) => resolveReference(reference, slugs);
  assert.deepEqual(resolve(` ${billing} `), { locator: billing });
  assert.deepEqual(resolve("faq/billing.md"), { locator: billing });
  assert.deepEqual(resolve("notes"), { locator: "file://notes" });
  assert.deepEqual(resolve("other-notes-1"), { locator: "file://other/notes-1.md" });
  assert.deepEqual(resolve("notes#12"), { locator: "file://notes", number: 12 });
  // The storage id keeps its own form, and the longest document wins.
  for (const [chunkId, locator] of [
    ["faq/billing.md:0", billing],
    [`${billing}:-1`, billing],
    ["guide.pdf#p3:1", "file://guide.pdf"],
    ["faq/billing.md:2:0", `${billing}:2`],
  ] as const) {
    assert.deepEqual(resolve(chunkId), { locator, chunkId });
  }
});

test("a wrong reference is refused with the nearest ones [FR-014, FR-017]", () => {
  const refused = (reference: string, message: RegExp, among = slugs) =>
    assert.throws(() => resolveReference(reference, among), {
      code: "reference",
      message,
    });
  refused("  ", /empty/);
  refused("other-note-1", /other-notes-1/);
  refused("zzz", /no document or passage "zzz"/);
  // "a" is the path of one document and the slug of another.
  const two = new Map([
    ["file://a", "a-1"],
    ["file://b", "a"],
  ]);
  refused("a", /file:\/\/a, file:\/\/b/, two);
});

test("a passage is found under the markup that its text lost [FR-014]", () => {
  const text = [
    "# Backups",
    "",
    "Every [night](https://example.test/night), a *copy* is made.",
    "",
    "## Keys",
    "Every night, the keys rotate.",
  ].join("\n");
  const passages = ["Backups", "Every night, a copy is made.", "Keys\nEvery night, the"];
  assert.deepEqual(startLines(text, passages), [1, 3, 5]);
  // Nothing in common: the line of the previous passage, never a later one.
  assert.deepEqual(startLines(text, ["Backups", "zzz", "Keys"]), [1, 1, 5]);
});
