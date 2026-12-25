// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import test from "node:test";

import { KnowledgeBaseError } from "../src/errors.ts";

test("an error has a code that a program can test, and a message [FR-017]", () => {
  const error = new KnowledgeBaseError("newer", "Upgrade the SDK.");
  assert.ok(error instanceof Error);
  assert.equal(error.name, "KnowledgeBaseError");
  assert.equal(error.code, "newer");
  assert.equal(error.message, "Upgrade the SDK.");
});
