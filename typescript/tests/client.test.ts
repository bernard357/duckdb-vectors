// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import test, { beforeEach } from "node:test";
import { setTimeout } from "node:timers/promises";

import { openKnowledgeBase } from "../src/client.ts";
import type { Answer, Call } from "../src/messages.ts";
import type { Embedder, OpenOptions } from "../src/types.ts";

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

  postMessage(call: Call, transfer: ArrayBuffer[] = []) {
    this.calls.push(structuredClone(call, { transfer }));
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

async function opened(files: OpenOptions = site(), id = 1) {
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

test("an opening that lasts too long fails, and the next one starts anew [FR-004, FR-005]", async () => {
  const files = site();
  const opening = openKnowledgeBase({ ...files, timeout: 20 });
  const [stuck] = PlayedWorker.all as [PlayedWorker];
  await assert.rejects(opening, { code: "start", message: /application\/wasm/ });
  assert.equal(stuck.ended, true);
  const { kb, worker } = await opened(files);
  assert.notEqual(worker, stuck);
  kb.close();
});

test("the limit does not end an opened knowledge base [FR-004]", async () => {
  const files = { ...site(), timeout: 20 };
  const { kb, worker } = await opened(files);
  await setTimeout(40);
  const search = kb.search("still here");
  worker.answer(worker.last, []);
  assert.deepEqual(await search, []);
});

test("an engine that never starts is not given to the next one [FR-005]", async () => {
  const files = site();
  const first = openKnowledgeBase({ ...files, timeout: 20 });
  const second = openKnowledgeBase({ ...files, timeout: 1000 });
  await assert.rejects(first, { code: "start" });
  // The second one still waits, and may have more luck. A third one does not join.
  const [slow] = PlayedWorker.all as [PlayedWorker];
  assert.equal(slow.ended, false);
  await opened(files);
  assert.equal(PlayedWorker.all.length, 2);
  slow.answer(slow.last, 1);
  (await second).close();
  assert.equal(slow.ended, true);
});

test("a database that opens too late is freed [FR-004, FR-006]", async () => {
  const files = site();
  const { kb, worker } = await opened(files, 1);
  const late = openKnowledgeBase({ ...files, timeout: 20 });
  const call = worker.last;
  await assert.rejects(late, { code: "start" });
  assert.equal(worker.ended, false);
  worker.answer(call, 2);
  assert.deepEqual([worker.last.command, worker.last.args], ["close", [2]]);
  kb.close();
});

test("a wrong address or a worker that is refused has a code [FR-017, FR-018]", async () => {
  const files = site();
  await assert.rejects(openKnowledgeBase({ ...files, engine: "http://" }), {
    code: "start",
    message: /http:\/\//,
  });
  const refuse = class {
    constructor() {
      throw new Error("refused by the policy");
    }
  };
  Object.assign(globalThis, { Worker: refuse });
  try {
    await assert.rejects(openKnowledgeBase(files), { code: "start", message: /policy/ });
  } finally {
    Object.assign(globalThis, { Worker: PlayedWorker });
  }
  await opened(files);
});

/** The database that the worker got, and the memory that came with it. */
function received(worker: PlayedWorker): Uint8Array {
  return (worker.last.args[0] as { database: Uint8Array }).database;
}

test("the bytes of a database stay usable by the application [FR-001]", async () => {
  const bytes = Uint8Array.of(1, 2, 3, 4);
  const { worker } = await opened({ ...site(), database: bytes });
  assert.deepEqual(received(worker), Uint8Array.of(1, 2, 3, 4));
  assert.deepEqual(bytes, Uint8Array.of(1, 2, 3, 4));
});

test("only the bytes given leave the application [FR-001]", async () => {
  // A part of a larger memory: a desktop application often has such a `Buffer`.
  const shared = Buffer.from("secret database secret");
  for (const part of [shared.subarray(7, 15), new Uint8Array(shared).subarray(7, 15)]) {
    const { worker } = await opened({ ...site(), database: part });
    const got = received(worker);
    assert.equal(new TextDecoder().decode(got), "database");
    assert.equal(got.buffer.byteLength, 8);
    assert.equal(new TextDecoder().decode(part), "database");
  }
  assert.equal(shared.toString(), "secret database secret");
});

test("a change of the bytes after the call has no effect [FR-001]", async () => {
  const bytes = Uint8Array.of(1, 2, 3);
  const opening = openKnowledgeBase({ ...site(), database: bytes });
  bytes.fill(9);
  const [worker] = PlayedWorker.all as [PlayedWorker];
  worker.answer(worker.last, 1);
  assert.deepEqual(received(worker), Uint8Array.of(1, 2, 3));
  (await opening).close();
});

test("something else than an address or bytes is refused [FR-001, FR-017]", async () => {
  for (const database of [undefined, null, 3, [1, 2], new ArrayBuffer(4)]) {
    const files = { ...site(), database } as unknown as OpenOptions;
    await assert.rejects(openKnowledgeBase(files), {
      code: "start",
      message: /address.*Uint8Array/,
    });
  }
  assert.equal(PlayedWorker.all.length, 0);
});

test("the time limit does not print the bytes [FR-004, FR-017]", async () => {
  const files = { ...site(), database: new Uint8Array(100), timeout: 20 };
  await assert.rejects(openKnowledgeBase(files), { message: /^The database did not open/ });
});

test("a database that is refused leaves the others working [FR-006]", async () => {
  const files = site();
  const { kb, worker } = await opened(files);
  const refused = openKnowledgeBase({ ...files, database: new Uint8Array(4) });
  const error = { code: "model", message: "another model" } as const;
  worker.onmessage!({ data: { id: worker.last.id, error } });
  await assert.rejects(refused, { code: "model" });
  assert.equal(worker.ended, false);
  const search = kb.search("still here");
  worker.answer(worker.last, ["hit"]);
  assert.deepEqual(await search, ["hit"]);
});

/** A model of the application, which keeps what it is asked. */
function application(embed: (text: string) => unknown = () => [0.5, -1]) {
  const asked: string[] = [];
  const model: Embedder = {
    model: "own:model",
    dimensions: 2,
    async embed(text: string) {
      assert.equal(this, model);
      asked.push(text);
      return embed(text) as number[];
    },
  };
  return { model, asked };
}

test("a model of the application runs in the page [FR-007]", async () => {
  const { model, asked } = application();
  const { kb, worker } = await opened({ ...site(), model }, 7);
  // The worker gets what it needs to check the file, and nothing to load.
  const [files] = worker.last.args as [{ model: unknown }];
  assert.deepEqual(files.model, { model: "own:model", dimensions: 2 });
  const search = kb.search("backups", { topK: 3 });
  await setTimeout(0);
  assert.deepEqual(asked, ["backups"]);
  assert.deepEqual(worker.last.args, [7, "backups", { topK: 3 }, [0.5, -1]]);
  worker.answer(worker.last, ["hit"]);
  assert.deepEqual(await search, ["hit"]);
});

test("the vector of the application can be a typed array [FR-007]", async () => {
  const { model } = application(() => Float32Array.of(0.5, -1));
  const { kb, worker } = await opened({ ...site(), model });
  void kb.search("backups");
  await setTimeout(0);
  assert.deepEqual(worker.last.args.at(-1), [0.5, -1]);
});

test("a wrong vector never reaches the database [FR-007, FR-017]", async () => {
  for (const wrong of [[1], [1, 2, 3], [1, Number.NaN], [1, "2"], [1, null], [], null, "ab"]) {
    const { model } = application(() => wrong);
    const { kb, worker } = await opened({ ...site(), model });
    const calls = worker.calls.length;
    await assert.rejects(kb.search("backups"), {
      code: "dimensions",
      message: /own:model.*2 numbers/,
    });
    assert.equal(worker.calls.length, calls);
  }
});

test("a failure of the model is the one of the application [FR-007]", async () => {
  const failure = new RangeError("no more credit");
  const { model } = application(() => {
    throw failure;
  });
  const { kb } = await opened({ ...site(), model });
  await assert.rejects(kb.search("backups"), (error) => error === failure);
});

test("closing ends a search that waits for the model [FR-007, FR-018]", async () => {
  const { model, asked } = application(() => new Promise(() => {}));
  const { kb } = await opened({ ...site(), model });
  const search = assert.rejects(kb.search("backups"), { code: "closed" });
  await setTimeout(0);
  kb.close();
  await search;
  await assert.rejects(kb.search("again"), { code: "closed" });
  assert.deepEqual(asked, ["backups"]);
});

test("something else than an address or a model is refused [FR-007, FR-017]", async () => {
  const { model } = application();
  for (const wrong of [
    ...[undefined, null, 3, {}],
    { ...model, model: 3 },
    { ...model, dimensions: "2" },
    { ...model, embed: undefined },
  ]) {
    const files = { ...site(), model: wrong } as unknown as OpenOptions;
    await assert.rejects(openKnowledgeBase(files), {
      code: "start",
      message: /address.*embed/,
    });
  }
  assert.equal(PlayedWorker.all.length, 0);
});
