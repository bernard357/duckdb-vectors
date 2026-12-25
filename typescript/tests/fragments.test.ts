// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import test from "node:test";

import { fragmentOf, slugify, slugRegistry } from "../src/fragments.ts";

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

test("two documents with one slug get a hash of their locator [FR-009]", async () => {
  const registry = await slugRegistry(["file://a/b.md", "file://a-b.md", "file://c.md"]);
  // hashlib.sha256(b"file://a/b.md").hexdigest()[:4], and the same for a-b.md
  assert.deepEqual([...registry.values()], ["a-b-c02e", "a-b-9f4a", "c"]);
  assert.equal(fragmentOf(registry.get("file://c.md")!, 3), "c#3");
});
