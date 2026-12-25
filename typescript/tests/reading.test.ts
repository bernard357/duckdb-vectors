// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import test from "node:test";

import { splitLines, takeLines } from "../src/reading.ts";

test("the lines are those of Python [FR-014]", () => {
  assert.deepEqual(splitLines(""), []);
  assert.deepEqual(splitLines("a\n"), ["a"]);
  assert.deepEqual(splitLines("a\r\nb\rc\n\nd"), ["a", "b", "c", "", "d"]);
  assert.deepEqual(splitLines("a\u2028b\u0085c\fd\x1ce"), ["a", "b", "c", "d", "e"]);
});

test("a reading takes whole lines, up to a limit [FR-015]", () => {
  const lines = ["été", "ab", "c"];
  assert.deepEqual(takeLines(lines, {}), { taken: lines, reason: "" });
  // Each line counts its bytes, 5 for the first one, and its end.
  const cut = { taken: ["été"], reason: "max_bytes" };
  assert.deepEqual(takeLines(lines, { maxBytes: 8 }), cut);
  assert.deepEqual(takeLines(lines, { maxBytes: 9 }).taken, ["été", "ab"]);
  assert.deepEqual(takeLines(lines, { maxLines: 1 }), { ...cut, reason: "max_lines" });
  assert.deepEqual(takeLines([], { maxLines: 1 }), { taken: [], reason: "" });
});

test("a line over the limit is cut at the end of a character [FR-015]", () => {
  const long = (maxBytes: number) => takeLines(["é🦆z"], { maxBytes }).taken;
  assert.deepEqual(long(1), [""]);
  assert.deepEqual(long(5), ["é"]);
  assert.deepEqual(long(6), ["é🦆"]);
  assert.deepEqual(takeLines(["\ufeffab"], { maxBytes: 4 }).taken, ["\ufeffa"]);
});

test("64 KB by default, and 1 MB at most [FR-015]", () => {
  const lines = new Array<string>(3000).fill("x".repeat(1023));
  assert.equal(takeLines(lines, {}).taken.length, 64);
  assert.equal(takeLines(lines, { maxBytes: 5_000_000 }).taken.length, 1024);
});
