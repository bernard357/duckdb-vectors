// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import test from "node:test";

import { closest } from "../src/closest.ts";

test("the nearest names come first, and far ones are left out [FR-017]", () => {
  const names = ["billing", "billing-rules", "backups", "keys"];
  assert.deepEqual(closest("biling", names), ["billing", "billing-rules"]);
  assert.deepEqual(closest("biling", names, 1), ["billing"]);
  assert.deepEqual(closest("zzz", names), []);
  assert.deepEqual(closest("", names), []);
});
