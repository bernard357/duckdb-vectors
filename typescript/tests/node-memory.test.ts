// Source: specs/203-typescript-notes/spec.md
import assert from "node:assert/strict";
import { type ChildProcess, spawn } from "node:child_process";
import { existsSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { createInterface } from "node:readline";
import test from "node:test";
import { setTimeout as sleep } from "node:timers/promises";

import { DuckDBInstance } from "@duckdb/node-api";

import { type MemoryBase, type NoteIn, openMemoryBase } from "../src/node/index.ts";
import { readNote } from "../src/node/notes.ts";
import { takeLock } from "../src/node/native.ts";
import { newBase, python } from "./memory-peer.ts";

function note(changes: Partial<NoteIn> = {}): NoteIn {
  return {
    text: "Refunds take 30 days for consumers.",
    title: "Refund delay",
    kind: "semantic",
    keywords: ["refund", "delay", "consumer"],
    tags: ["billing"],
    context: "Delay of refunds, from the policy of 2026.",
    ...changes,
  };
}

function files(root: string): string[] {
  const memory = path.join(root, "pages/memory");
  if (!existsSync(memory)) return [];
  return readdirSync(memory, { recursive: true, encoding: "utf8" }).filter((one) =>
    /\.(?:md|yaml|tmp)$/.test(one),
  );
}

const titles = (answer: { notes: { title: string }[] }) =>
  answer.notes.map(({ title }) => title).sort();

function refused(code: string, message: RegExp) {
  return { name: "KnowledgeBaseError", code, message };
}

test("Python uses the notes of Node, and Node those of Python [FR-012, FR-016]", async () => {
  const root = newBase();
  const node = await openMemoryBase({ manifest: root });
  // The first note comes before any document: Node creates the database.
  const first = (await node.remember({ notes: [note()] })).notes[0]!;
  assert.equal(first.outcome, "written");
  assert.equal(first.searchable, true);

  const peer = python(root);
  try {
    const indexed = await peer.call("index");
    assert.deepEqual([indexed.embedded, indexed.written, indexed.pruned], [2, 2, 0]);
    const recalled = await peer.call("recall", { query: "refund delay" });
    assert.equal(recalled.notes[0].version, first.version);

    const change = { id: first.id, version: first.version, tags: ["invoices"] };
    const corrected = await peer.call("correct_notes", { changes: [change] });
    assert.equal(corrected.notes[0].outcome, "corrected");
    const shown = (await node.recall({ ids: [first.id] })).notes[0]!;
    assert.deepEqual([shown.tags, shown.version], [["invoices"], corrected.notes[0].version]);

    const links = { supersedes: [first.id] };
    const second = await peer.call("remember", {
      notes: [note({ title: "From Python", text: "Refunds take 14 days.", links })],
    });
    assert.equal(second.written, true);
    assert.deepEqual(titles(await node.recall()), ["From Python"]);

    const third = await node.remember({
      notes: [
        note({
          title: "From Node",
          text: "Refunds take 7 days.",
          links: { supersedes: [second.notes[0].id] },
        }),
      ],
    });
    assert.equal(third.notes[0]!.searchable, true);
    assert.deepEqual(titles(await peer.call("recall")), ["From Node"]);

    const again = await peer.call("index");
    assert.deepEqual([again.embedded, again.written, again.pruned], [0, 0, 0]);
  } finally {
    await peer.close();
  }
});

interface Writer {
  child: ChildProcess;
  lines: AsyncIterator<string>;
}

async function writer(root: string, name: string, count: number): Promise<Writer> {
  const script = path.join(import.meta.dirname, "memory-writer.ts");
  const child = spawn(process.execPath, [script, root, name, String(count)], {
    stdio: ["ignore", "pipe", "inherit"],
  });
  const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
  assert.equal((await lines.next()).value, "ready");
  return { child, lines };
}

test("writers of both languages lose no note [FR-002, FR-014]", async () => {
  const root = newBase();
  const node = await openMemoryBase({ manifest: root });
  await node.remember({ notes: [note()] });
  const peers = [python(root), python(root)];
  const writers = await Promise.all(["ana", "bob"].map((name) => writer(root, name, 4)));
  const inside = Array.from({ length: 4 }, (_, at) =>
    node.remember({ notes: [note({ title: `In ${at}`, text: `Inside, the number ${at}.` })] }),
  );
  const outside = peers.map(async (peer, who) => {
    for (let at = 0; at < 4; at++) {
      const given = note({ title: `Py ${who} ${at}`, text: `Python ${who} says ${at}.` });
      const answer = await peer.call("remember", { notes: [given] });
      assert.equal(answer.notes?.[0].outcome, "written", JSON.stringify(answer));
    }
    await peer.close();
  });
  const ended = writers.map(async ({ lines }) => {
    for (let at = 0; at < 4; at++) {
      assert.equal(JSON.parse((await lines.next()).value).outcome, "written");
    }
  });
  await Promise.all([...inside, ...outside, ...ended]);

  const notes = files(root).filter((one) => one.endsWith(".md"));
  assert.equal(notes.length, 1 + 4 + 8 + 8);
  // Each note is in the index too: nobody wrote over the rows of another one.
  const { total } = await node.list_chunks({ filters: { "memory.status": "active" } });
  assert.equal(total, notes.length);
});

test("a writer that is killed leaves no half note, and no lock [FR-015]", async () => {
  const root = newBase();
  const node = await openMemoryBase({ manifest: root });
  await node.remember({ notes: [note()] });
  const memory = path.join(root, "pages/memory");
  for (const delay of [0, 15, 40, 90]) {
    const { child, lines } = await writer(root, `killed-${delay}`, 1000);
    await lines.next();
    await sleep(delay);
    const closed = new Promise((resolve) => child.once("close", resolve));
    child.kill("SIGKILL");
    await closed;
    for (const name of files(root).filter((one) => one.endsWith(".md"))) {
      const { note: read } = readNote(path.join(memory, name));
      assert.ok(read.tags.length > 0, `${name} has no attributes`);
    }
    const started = performance.now();
    const text = `After the writer of ${delay} ms.`;
    const { notes } = await node.remember({ notes: [note({ title: `After ${delay}`, text })] });
    assert.equal(notes[0]!.searchable, true);
    assert.ok(performance.now() - started < 5000, "the lock was not free at once");
  }
  // What the dead writers wrote and did not index comes with the next refresh.
  const answer = await node.index_notes();
  const { total } = await node.list_chunks({ filters: { "memory.id": { exists: true } } });
  assert.equal(total, answer.files);
  assert.equal(answer.skipped, undefined);
});

test("a memory is written only when its owner allows it [FR-013]", async () => {
  const closed = newBase("memory: {}\n");
  const reader = await openMemoryBase({ manifest: closed });
  await assert.rejects(
    reader.remember({ notes: [note()] }),
    refused("read-only", /`memory.write: true`/),
  );
  assert.deepEqual(files(closed), []);
  const without = await openMemoryBase({ manifest: newBase("") });
  await assert.rejects(without.recall(), refused("no-memory", /section `memory`/));
});

test("a busy memory refuses the call, and a busy index keeps the note [FR-002, FR-010]", async (t) => {
  const root = newBase("memory:\n  write: true\n");
  process.env["DUCKDB_VECTORS_LOCK_TIMEOUT"] = "0.3";
  t.after(() => delete process.env["DUCKDB_VECTORS_LOCK_TIMEOUT"]);
  const node = await openMemoryBase({ manifest: root });
  await node.remember({ notes: [note()] });
  const before = files(root);

  const free = await takeLock(path.join(root, ".duckdb-vectors"), 1);
  await assert.rejects(
    node.remember({ notes: [note({ text: "Another." })] }),
    refused("busy", /another writer is at work, nothing is written/),
  );
  free();
  assert.deepEqual(files(root), before);

  // Another process has the database, as an indexing job does.
  const holder = spawn(
    process.execPath,
    [
      "--input-type=module",
      "-e",
      `import { DuckDBInstance } from "@duckdb/node-api";
       const held = await DuckDBInstance.create(process.argv[1]);
       console.log("held"); setInterval(() => held, 1000);`,
      path.join(root, "vectors.duckdb"),
    ],
    { cwd: path.resolve(import.meta.dirname, ".."), stdio: ["ignore", "pipe", "inherit"] },
  );
  const closed = new Promise((resolve) => holder.once("close", resolve));
  try {
    await createInterface({ input: holder.stdout })[Symbol.asyncIterator]().next();
    await assert.rejects(node.recall(), refused("busy", /is locked by another process/));
    const answer = await node.remember({ notes: [note({ text: "Kept.", title: "Kept" })] });
    assert.equal(answer.written, true);
    assert.equal(answer.notes[0]!.searchable, false);
    assert.match(answer.notes[0]!.reason!, /^the note is kept, and the next indexing/);
    assert.match(answer.next!, /call `index`/);
  } finally {
    holder.kill("SIGKILL");
    await closed;
  }
  await node.index_notes();
  assert.ok(titles(await node.recall()).includes("Kept"));
});

test("between two calls, another program has the database [FR-002]", async () => {
  const root = newBase();
  const node = await openMemoryBase({ manifest: root });
  await node.remember({ notes: [note()] });
  await node.recall({ query: "refund" });
  const { child, lines } = await writer(root, "other", 1);
  assert.equal(JSON.parse((await lines.next()).value).searchable, true);
  await new Promise((resolve) => child.once("close", resolve));
  assert.equal((await node.recall()).returned, 2);
});

test("the notes that a person changes come back in the index [FR-017]", async () => {
  const root = newBase();
  const node: MemoryBase = await openMemoryBase({ manifest: root });
  await node.remember({
    notes: [note(), note({ title: "Lunch", text: "Lunch is at noon." })],
  });
  const memory = path.join(root, "pages/memory");
  const [lunch, refund] = files(root)
    .filter((one) => one.endsWith(".md"))
    .map((one) => path.join(memory, one))
    .sort() as [string, string];
  writeFileSync(refund, readFileSync(refund, "utf8").replace("30 days", "60 days"));
  rmSync(lunch);
  writeFileSync(path.join(memory, "draft.md"), "# Not a note\n");
  const answer = await node.index_notes();
  assert.deepEqual([answer.files, answer.removed], [1, 1]);
  assert.match(answer.skipped!["file://memory/draft.md"]!, /memory.id/);
  const { notes } = await node.recall({ query: "refund" });
  assert.deepEqual(notes.map(({ text }) => text), ["Refunds take 60 days for consumers."]);
});

test("the files are restored when one of them cannot be written [FR-010]", async (t) => {
  if (process.platform === "win32" || process.getuid?.() === 0) return t.skip("no rights");
  const { chmodSync } = await import("node:fs");
  const root = newBase();
  const node = await openMemoryBase({ manifest: root });
  const [old] = (await node.remember({ notes: [note()] })).notes;
  const before = files(root);
  const year = path.join(root, "pages/memory", before[0]!.slice(0, 4));
  chmodSync(year, 0o500);
  try {
    await assert.rejects(
      node.remember({
        notes: [note({ text: "New.", links: { supersedes: [old!.id] } })],
      }),
      refused("read-only", /cannot be written by the user/),
    );
  } finally {
    chmodSync(year, 0o700);
  }
  assert.deepEqual(files(root), before);
  assert.equal((await node.recall()).notes[0]!.status, "active");
});

test("the tables that Node creates are those of Python [FR-016]", async () => {
  const [ours, theirs] = [newBase(), newBase()];
  await (await openMemoryBase({ manifest: ours })).remember({ notes: [note()] });
  const peer = python(theirs);
  await peer.call("remember", { notes: [note()] });
  await peer.close();
  const tables = async (root: string) => {
    const instance = await DuckDBInstance.create(path.join(root, "vectors.duckdb"));
    const connection = await instance.connect();
    const reader = await connection.runAndReadAll(
      `SELECT sql FROM duckdb_tables() WHERE schema_name = 'main'
       UNION ALL SELECT sql FROM duckdb_indexes() WHERE schema_name = 'main'
       UNION ALL SELECT sql FROM duckdb_views() WHERE NOT internal ORDER BY sql`,
    );
    connection.closeSync();
    instance.closeSync();
    return reader.getRowsJS().flat();
  };
  assert.deepEqual(await tables(ours), await tables(theirs));
});
