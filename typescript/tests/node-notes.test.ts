// Source: specs/203-typescript-notes/spec.md
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";

import { cleaned, InvalidNoteError, newId, type Note, type NoteIn, readNote, withAttributes } from "../src/node/notes.ts";
import { LayoutError } from "../src/node/yaml.ts";

const NOTE: NoteIn = {
  text: "Refunds take 30 days.",
  title: " Refund delay ",
  kind: "semantic",
  keywords: ["refund", "Refund", "delay", "consumer"],
  tags: ["Billing Team", "billing_team"],
  context: "Delay of refunds.",
};

test("a note is stored in one form [FR-009]", () => {
  const { note, problems } = cleaned({ ...NOTE, observed: "2026-12-27T10:00:00+02:00" });
  assert.deepEqual(problems, []);
  assert.equal(note.title, "Refund delay");
  assert.deepEqual(note.keywords, ["refund", "delay", "consumer"]);
  assert.deepEqual(note.tags, ["billing-team"]);
  assert.equal(note.observed, "2026-12-27T08:00:00Z");
});

test("every problem of a note comes at once [FR-009]", () => {
  const { problems } = cleaned({
    ...NOTE,
    text: " ",
    title: "x".repeat(101),
    kind: "opinion" as NoteIn["kind"],
    tags: ["a", "b", "c", "d", "e", "f"],
    observed: "soon",
  });
  assert.deepEqual(problems.map((one) => one.split(":")[0]), [
    ...["observed", "text", "title", "kind", "tags"],
  ]);
});

test("an id is the date and the title, and a number if needed [FR-009]", () => {
  const at = "2026-12-27T10:00:00Z";
  assert.equal(newId(at, "L’été à Zürich!", new Set()), "20261227-l-ete-a-zurich");
  assert.equal(newId(at, "旅行", new Set(["20261227-note"])), "20261227-note-2");
  assert.ok(newId(at, "word ".repeat(30), new Set()).length <= 69);
});

test("a file that is not a note says why [FR-009]", (t) => {
  const root = mkdtempSync(path.join(tmpdir(), "notes-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const file = path.join(root, "a.md");
  for (const [content, message] of [
    ["# Title\n", /memory.id: .*; memory.kind: .*; memory.status: .*; memory.created: /],
    ["---\na: [1\n---\nText", /the front matter does not parse/],
    [Buffer.from([0xff, 0xfe, 0x41]), /the file is not UTF-8 text/],
  ] as const) {
    writeFileSync(file, content);
    assert.throws(() => readNote(file), (error: Error) => {
      assert.ok(error instanceof InvalidNoteError);
      assert.match(error.message, message);
      return true;
    });
  }
});

test("a key of a person is kept as it is, or the change is refused [FR-011]", () => {
  const at = "2026-12-27T10:00:00Z";
  const note: Note = {
    ...cleaned(NOTE).note,
    id: "20261227-refund-delay",
    version: "1-00000000",
    status: "active",
    created: at,
    updated: at,
    updated_by: "agent",
    revision: 1,
    links: {},
    observed: undefined,
    origin: [],
    sources: [],
    locator: "file://memory/a.md",
  };
  const kept = withAttributes("memory: {owner: Ana}\nb: yes # why\n", note);
  assert.match(kept, /^  owner: Ana$/m);
  assert.match(kept, /^b: yes # why$/m);
  assert.throws(() => withAttributes("memory: {2026: x}\n", note), LayoutError);
});
