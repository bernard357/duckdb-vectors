// Source: specs/203-typescript-notes/spec.md
import assert from "node:assert/strict";
import test from "node:test";

import {
  compare,
  dumps,
  Float,
  length,
  loads,
  Moment,
  repr,
  strip,
  text,
  words,
} from "../src/node/python.ts";

test("a number is written as by Python [FR-012]", () => {
  const shown = [1, 1e16, 1e15, 1e-5, 0.0001, 123456.789, -0, 2.5e-7, 1e22, Infinity];
  assert.deepEqual(
    shown.map((value) => String(new Float(value))),
    ["1.0", "1e+16", "1000000000000000.0", "1e-05", "0.0001", "123456.789", "-0.0"].concat(
      ["2.5e-07", "1e+22", "inf"],
    ),
  );
});

test("JSON keeps its numbers and its order, and is written as by Python [FR-009]", () => {
  const json = '{"b": 1.0, "a": [1, 12345678901234567890, null, true], "é": "\\u00e9"}';
  const value = loads(json);
  assert.equal(
    dumps(value),
    '{"b": 1.0, "a": [1, 12345678901234567890, null, true], "\\u00e9": "\\u00e9"}',
  );
  assert.equal(
    dumps(value, { sorted: true, ascii: false, compact: true }),
    '{"a":[1,12345678901234567890,null,true],"b":1.0,"é":"é"}',
  );
});

test("a text is cut, counted and compared as by Python [FR-009]", () => {
  assert.equal(strip("\u00a0\u2003 a b\x1c\n"), "a b");
  assert.deepEqual(words("  a\u3000b\tc "), ["a", "b", "c"]);
  assert.equal(length("a🎉"), 2);
  assert.ok(compare("\uffff", "🎉") < 0);
  assert.equal(repr("it's"), `"it's"`);
  assert.equal(repr(`it's "a"`), `'it\\'s "a"'`);
  assert.deepEqual([null, true, 3, new Moment("2026-12-27")].map(text), [
    ...["None", "True", "3", "2026-12-27"],
  ]);
});
