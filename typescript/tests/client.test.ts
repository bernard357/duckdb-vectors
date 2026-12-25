// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import test, { beforeEach } from "node:test";

import { openKnowledgeBase } from "../src/client.ts";
import type { Answer, Call } from "../src/messages.ts";

/** A worker played by the test: it keeps the calls until the test answers. */
class PlayedWorker {
  static all: PlayedWorker[] = [];
  readonly address: string;
  readonly calls: Call[] = [];
  ended = false;
  onmessage: ((event: { data: Answer }) => void) | undefined;
  onerror: ((event: { message: string }) => void) | undefined;

  constructor(address: string) {
    this.address = address;
    PlayedWorker.all.push(this);
  }

  postMessage(call: Call) {
    this.calls.push(structuredClone(call));
  }

  terminate() {
    this.ended = true;
  }

  answer(call: Call, value: unknown) {
    this.onmessage!({ data: { id: call.id, value } });
  }

  get last(): Call {
    return this.calls.at(-1)!;
  }
}

Object.assign(globalThis, { Worker: PlayedWorker });
beforeEach(() => {
  PlayedWorker.all = [];
});

let sites = 0;
/** The files of a new site, so that a test never meets the worker of another. */
function site() {
  const base = `https://site${++sites}.test/kb/`;
  return {
    database: `${base}a.duckdb`,
    model: `${base}model/`,
    engine: `${base}duckdb/`,
    worker: `${base}worker.js`,
  };
}

async function opened(files = site(), id = 1) {
  const opening = openKnowledgeBase(files);
  const worker = PlayedWorker.all.at(-1)!;
  worker.answer(worker.last, id);
  return { kb: await opening, worker };
}

test("the work is done in the worker, with the files given [FR-019, FR-021]", async () => {
  const files = site();
  const { kb, worker } = await opened(files, 7);
  assert.equal(worker.address, files.worker);
  const { worker: _, ...others } = files;
  assert.deepEqual(worker.last.args, [others]);
  const search = kb.search("backups", { topK: 3 });
  assert.equal(worker.last.command, "search");
  assert.deepEqual(worker.last.args, [7, "backups", { topK: 3 }]);
  worker.answer(worker.last, ["hit"]);
  assert.deepEqual(await search, ["hit"]);
});

test("documents are listed and read in the worker [FR-014, FR-016, FR-021]", async () => {
  const { kb, worker } = await opened(site(), 7);
  const read = kb.read("billing#2", { maxLines: 5 });
  assert.equal(worker.last.command, "read");
  assert.deepEqual(worker.last.args, [7, "billing#2", { maxLines: 5 }]);
  worker.answer(worker.last, { text: "…" });
  assert.deepEqual(await read, { text: "…" });
  const documents = kb.documents();
  assert.deepEqual([worker.last.command, worker.last.args], ["documents", [7]]);
  worker.answer(worker.last, []);
  assert.deepEqual(await documents, []);
});

test("two questions at once get their own answers [FR-021]", async () => {
  const { kb, worker } = await opened();
  const both = [kb.search("first"), kb.search("second")];
  const [first, second] = worker.calls.slice(-2) as [Call, Call];
  worker.answer(second, ["2"]);
  worker.answer(first, ["1"]);
  assert.deepEqual(await Promise.all(both), [["1"], ["2"]]);
});

test("the same files give one worker, ended by the last one [FR-006]", async () => {
  const files = site();
  const { kb: a, worker } = await opened(files, 1);
  const { kb: b } = await opened({ ...files, database: `${files.engine}b.duckdb` }, 2);
  assert.equal(PlayedWorker.all.length, 1);
  a.close();
  a.close();
  assert.deepEqual([worker.last.command, worker.last.args], ["close", [1]]);
  assert.equal(worker.ended, false);
  const search = b.search("still here");
  worker.answer(worker.last, []);
  assert.deepEqual(await search, []);
  b.close();
  assert.equal(worker.ended, true);
  await opened(files);
  assert.equal(PlayedWorker.all.length, 2);
});

test("another engine has its own worker [FR-006]", async () => {
  const files = site();
  await opened(files);
  await opened({ ...files, engine: `${files.engine}other/` });
  assert.equal(PlayedWorker.all.length, 2);
});

test("closing ends the calls that wait, and refuses the next [FR-018]", async () => {
  const files = site();
  const { kb: a } = await opened(files, 1);
  const { kb: b, worker } = await opened(files, 2);
  const lost = assert.rejects(a.search("lost"), { code: "closed" });
  const kept = b.search("kept");
  const call = worker.last;
  a.close();
  await lost;
  worker.answer(call, ["kept"]);
  assert.deepEqual(await kept, ["kept"]);
  await assert.rejects(a.search("late"), { code: "closed" });
});

test("a failed opening leaves nothing, and can be tried again [FR-005]", async () => {
  const files = site();
  const opening = openKnowledgeBase(files);
  const [worker] = PlayedWorker.all as [PlayedWorker];
  const error = { code: "start", message: "a.duckdb answered 404" } as const;
  worker.onmessage!({ data: { id: worker.last.id, error } });
  await assert.rejects(opening, { name: "KnowledgeBaseError", ...error });
  assert.equal(worker.ended, true);
  await opened(files);
  assert.equal(PlayedWorker.all.length, 2);
});

test("a worker that cannot start is named [FR-017]", async () => {
  const files = site();
  const opening = openKnowledgeBase(files);
  PlayedWorker.all[0]!.onerror!({ message: "" });
  await assert.rejects(opening, { code: "start", message: /worker\.js/ });
});
