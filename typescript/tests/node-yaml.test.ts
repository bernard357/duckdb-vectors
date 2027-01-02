// Source: specs/203-typescript-notes/spec.md
import assert from "node:assert/strict";
import test from "node:test";

import { dumps, type Mapping, jsonNative } from "../src/node/python.ts";
import { dump, LayoutError, load, loadMapping, setBlock } from "../src/node/yaml.ts";
import { conformanceSet } from "./conformance-set.ts";

test("YAML is read, written and changed as by Python [FR-011]", async (t) => {
  const { yaml } = await (await conformanceSet()).json("writes/expected.json");

  for (const { yaml: text, json, dumped } of yaml.read) {
    await t.test(`reads and writes ${JSON.stringify(text).slice(0, 50)} [FR-011]`, () => {
      if (json === null) return assert.throws(() => load(text));
      const held = load(text) as Mapping;
      assert.equal(dumps(jsonNative(held), { sorted: true }), json);
      assert.equal(dumps(jsonNative(load(dumped)), { sorted: true }), json);
      // A merged mapping, or a key that is a number, is read and never written.
      if (text.includes("<<")) assert.throws(() => dump(held), LayoutError);
      else assert.equal(dumps(load(dump(held))), dumps(held));
    });
  }

  const value: Mapping = new Map(Object.entries(yaml.value));
  for (const { before, after } of yaml.blocks) {
    await t.test(`changes ${JSON.stringify(before).slice(0, 50)} [FR-011]`, () => {
      if (after === null) {
        assert.throws(() => setBlock(before, "memory", value), LayoutError);
      } else assert.equal(setBlock(before, "memory", value), after);
    });
  }
});

test("a value that cannot be written as it was is refused [FR-011]", () => {
  const held = loadMapping("memory: {owner: {2026: x}}\n").get("memory") as Mapping;
  assert.throws(() => setBlock("a: 1\n", "memory", held), LayoutError);
  const top = loadMapping("memory: {2026: x}\n").get("memory") as Mapping;
  assert.throws(() => setBlock("a: 1\n", "memory", top), LayoutError);
});

test("a line break that few editors show is refused, never lost [FR-011]", () => {
  for (const sign of ["\x85", "\u2028", "\u2029"]) {
    assert.throws(() => setBlock(`a: b${sign}c\n`, "memory", new Map()), LayoutError);
  }
});
