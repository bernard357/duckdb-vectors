// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import test from "node:test";

import { compileFilter, conceptIris, moment, type Vocabulary } from "../src/filters.ts";
import type { Filter } from "../src/types.ts";

const vocabulary: Vocabulary = {
  paths: new Set(["$.audience", "$.topics[*]", "$.mixed", "$.mixed[*]", "$.title"]),
  concepts: new Map([["kb:database", "https://kb.test/database"]]),
};
const compile = (filter: unknown) => compileFilter(filter as Filter, vocabulary);
const refused = (filter: unknown, message: RegExp) =>
  assert.throws(() => compile(filter), { code: "filter", message });

test("a value is never in the text of the query [FR-011]", () => {
  const hostile = "x'); DROP TABLE chunks; --";
  for (const filter of [
    { audience: hostile },
    { audience: { in: [hostile], caseInsensitive: true } },
    { audience: { prefix: hostile, contains: hostile, ne: hostile, type: hostile } },
    { title: { contains: hostile }, locator: hostile },
  ]) {
    const { text, params } = compile(filter);
    assert.ok(!/drop/i.test(text), text);
    assert.ok(params.some((value) => /drop/i.test(String(value))));
    assert.equal(text.split("?").length - 1, params.length);
  }
});

test("a list is found with or without its mark [FR-011]", () => {
  assert.ok(compile({ topics: "sql" }).params.includes("$.topics[*]"));
  assert.ok(compile({ "topics[*]": "sql" }).params.includes("$.topics[*]"));
  // Some documents have one value, and others a list.
  const { params } = compile({ mixed: "sql" });
  assert.deepEqual(params.slice(0, 2), ["$.mixed", "$.mixed[*]"]);
});

test("a built-in field hides the attribute with its name [FR-011]", () => {
  assert.ok(!compile({ title: "Guide" }).text.includes("chunk_attributes"));
  assert.ok(compile({ "$.title": "Guide" }).text.includes("chunk_attributes"));
});

test("a refusal gives what is valid [FR-012, FR-017]", () => {
  refused({ audiance: "staff" }, /'audiance'.*audience.*topics/);
  refused({ audience: { like: "x" } }, /like.*prefix/);
  refused({ title: { gt: "a" } }, /'gt'.*'title'.*contains/);
  refused({ position: { prefix: "1" } }, /'prefix'.*'position'.*gte/);
  refused({ "topics[*]": { under: "kb:database" } }, /skos\.subject/);
  refused({ "skos.subject": { under: "kb:databse" } }, /kb:database/);
  refused({ cluster_group: "draft/1" }, /cluster_group.*not in the SDK/);
  refused({ indexed_at: { gte: "soon" } }, /ISO 8601/);
});

test("a long list of names starts with the closest ones [FR-012, FR-017]", () => {
  const paths = new Set(["$.audience"]);
  for (let i = 0; i < 60; i++) paths.add(`$.a${i}`);
  assert.throws(() => compileFilter({ audiance: "x" }, { paths }), {
    message: /valid attributes: audience, .*, and 45 more$/,
  });
});

test("a value that JSON cannot carry is refused [FR-012]", () => {
  for (const value of [undefined, null, Number.NaN, Infinity, 1n, new Date()]) {
    refused({ audience: value }, /./);
    refused({ audience: { in: ["staff", value] } }, /./);
  }
  for (const filter of [[], "audience", 3, {}]) refused(filter, /filter/);
  // DuckDB would fail on these ones, with a message about its own functions.
  refused({ audience: { prefix: 1 } }, /'prefix' takes a text/);
  refused({ audience: { contains: true } }, /'contains' takes a text/);
});

test("times are read as Python reads them [FR-011]", () => {
  for (const [value, wanted] of [
    ["2026-12-22", "2026-12-22 00:00:00.000000"],
    ["20261222", "2026-12-22 00:00:00.000000"],
    ["2026-12-22T21", "2026-12-22 21:00:00.000000"],
    ["2026-12-22 21:05", "2026-12-22 21:05:00.000000"],
    ["2026-12-22T210507", "2026-12-22 21:05:07.000000"],
    ["2026-12-22T21:05:07.1234567", "2026-12-22 21:05:07.123456"],
    ["2026-12-22T21:05:07,5Z", "2026-12-22 21:05:07.500000"],
    ["2026-01-01T00:30:00+02:00", "2025-12-31 22:30:00.000000"],
    ["2026-12-31T23:30:00-0130", "2027-01-01 01:00:00.000000"],
    ["2024-02-29T00:00:00+00", "2024-02-29 00:00:00.000000"],
    ["0050-01-01", "0050-01-01 00:00:00.000000"],
  ]) {
    assert.equal(moment(value), wanted, value);
  }
  for (const value of [
    ..."soon,2026,2026-12,2026-02-30,2025-02-29,2026-13-01,2026-1-1".split(","),
    ..."0000-01-01,2026-12-22T,2026-12-22T24:00,2026-12-22T21:60".split(","),
    ..."2026-12-22T21:05:60,2026-12-22T2105:07,2026-12-22Z, 2026-12-22".split(","),
    "2026-12-22T21:05+24:00",
    5,
    null,
  ]) {
    assert.equal(moment(value), undefined, String(value));
  }
});

test("a concept has the longest prefix that leaves a simple name [FR-011]", () => {
  const prefixes = { a: "https://kb.test/", b: "https://kb.test/sub/", c: "https://x/" };
  const iris = ["https://kb.test/sub/été", "https://kb.test/a/b", "https://kb.test/a-1.x"];
  assert.deepEqual(
    [...conceptIris(prefixes, iris)],
    [
      ["b:été", iris[0]],
      [iris[1], iris[1]],
      ["a:a-1.x", iris[2]],
    ],
  );
});
