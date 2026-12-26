// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import test from "node:test";

import { type Pause, tooLong } from "./browser/pauses.ts";

function pause(during: string, milliseconds: number): Pause {
  return { seenBy: "timer", during, after: milliseconds, milliseconds };
}
const ENGINE = "control: download the engine";

test("a page may stop for 50 ms, and no more [FR-021]", () => {
  assert.deepEqual(tooLong([pause("open", 50), pause("search", 50)], []), []);
  const long = [pause("open", 51), pause("search", 51)];
  assert.deepEqual(tooLong(long, []), long);
});

test("an opening may stop as the same downloads do without the SDK [FR-021]", () => {
  const without = [pause(ENGINE, 442)];
  assert.deepEqual(tooLong([pause("open", 484)], without), []);
  const long = [pause("open", 885)];
  assert.deepEqual(tooLong(long, without), long);
});

test("a browser that stops for downloads excuses nothing else [FR-021]", () => {
  const long = [pause("search", 60), pause("read", 60), pause("filter", 60)];
  assert.deepEqual(tooLong(long, [pause(ENGINE, 442)]), long);
});

test("a short pause without the SDK, or not in a download, excuses nothing [FR-021]", () => {
  const long = [pause("open", 60)];
  assert.deepEqual(tooLong(long, [pause(ENGINE, 45)]), long);
  assert.deepEqual(tooLong(long, [pause("control: parse the tokenizer", 400)]), long);
});
