// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import test from "node:test";

import { asLocator, localPath } from "../src/locator.ts";

test("a locator gives its path, and a bare path is kept [FR-014]", () => {
  assert.equal(localPath("file://faq/billing.md"), "faq/billing.md");
  assert.equal(localPath("memory://session/42/notes"), "session/42/notes");
  assert.equal(localPath("faq/billing.md"), "faq/billing.md");
});

test("a bare path is read as a file, as in Python [FR-011]", () => {
  assert.equal(asLocator("notes.md"), "file://notes.md");
  assert.equal(asLocator("memory://a"), "memory://a");
  assert.equal(asLocator("  memory:://a/b.md "), "memory://a/b.md");
  assert.equal(asLocator(""), "");
});

test("the path is opaque [FR-011]", () => {
  for (const path of ["a\\b.md", "a%20b.md", "Guides/Getting Started.md", "faq:3"]) {
    assert.equal(asLocator(`memory://${path}`), `memory://${path}`);
    assert.equal(localPath(`memory://${path}`), path);
  }
});

test("a value that is no locator is left to the caller [FR-011]", () => {
  // The cases that Python refuses in tests/test_duckdb_vectors_locator.py.
  const refused = ["file://", "file:///a/b.md", "file://a/", "file://a//b.md"];
  for (const value of [...refused, "file://./a.md", "file://a/../b.md"]) {
    assert.equal(localPath(value), value);
  }
  assert.equal(asLocator("/etc/hosts"), "/etc/hosts");
  assert.equal(asLocator("../a.md"), "../a.md");
});
