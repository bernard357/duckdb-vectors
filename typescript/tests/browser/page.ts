/** The page of the browser tests. The test drives it with `window.harness`. */
import {
  type Filter,
  type KnowledgeBase,
  KnowledgeBaseError,
  openKnowledgeBase,
} from "../../src/index.ts";
import type { Report } from "../replay.ts";
import type { ReplayRequest } from "./replay-worker.ts";

const opened: KnowledgeBase[] = [];
let longest = 0;

/** A page that is free runs this every few milliseconds. */
function watch(before = performance.now()) {
  setTimeout(() => {
    longest = Math.max(longest, performance.now() - before);
    watch();
  });
}

const harness = {
  watch: () => watch(),
  longestPause: () => longest,

  /** Relative addresses, as an application writes them. */
  async open(database: string, model: string, worker = "knowledge/worker.js") {
    const started = performance.now();
    opened.push(await openKnowledgeBase({ database, model, engine: "knowledge/engine/", worker }));
    return performance.now() - started;
  },

  /** As a desktop application: it reads the file itself, and keeps its bytes. */
  async openBytes(address: string) {
    const file = new Uint8Array(await (await fetch(address)).arrayBuffer());
    // In the middle of a larger memory, as a file read by Node often is.
    const memory = new Uint8Array(file.length + 200).fill(7);
    memory.set(file, 100);
    const database = memory.subarray(100, 100 + file.length);
    const files = { model: "knowledge/model/", engine: "knowledge/engine/" };
    opened.push(
      await openKnowledgeBase({ database, ...files, worker: "knowledge/worker.js" }),
    );
    return database.length > 0 && database.every((byte, i) => byte === file[i]);
  },

  /** As an application with a model of its own, here the vectors of a recording. */
  async openWith(database: string, model: string, vectors: [string, number[]][]) {
    const known = new Map(vectors);
    const embedder = {
      model,
      dimensions: vectors[0]![1].length,
      embed: async (text: string) => known.get(text)!,
    };
    const files = { engine: "knowledge/engine/", worker: "knowledge/worker.js" };
    try {
      opened.push(await openKnowledgeBase({ database, model: embedder, ...files }));
      return "opened";
    } catch (error) {
      return error instanceof KnowledgeBaseError ? error.code : String(error);
    }
  },

  /** Several at once, before anything is loaded. */
  async openTogether(databases: string[]) {
    const files = {
      model: "knowledge/model/",
      engine: "knowledge/engine/",
      worker: "knowledge/worker.js",
    };
    const all = databases.map((database) => openKnowledgeBase({ database, ...files }));
    for (const kb of await Promise.all(all)) opened.push(kb);
  },

  async search(kb: number, text: string, topK: number) {
    const started = performance.now();
    const hits = await opened[kb]!.search(text, { topK });
    const milliseconds = performance.now() - started;
    return { milliseconds, fragments: hits.map((hit) => hit.fragment) };
  },

  /** The code of the error of an opening, or "opened". It is closed at once. */
  async tryToOpen(database: string, timeout: number) {
    try {
      const files = { database, model: "knowledge/model/", engine: "knowledge/engine/" };
      const worker = "knowledge/worker.js";
      (await openKnowledgeBase({ ...files, worker, timeout })).close();
      return "opened";
    } catch (error) {
      return error instanceof KnowledgeBaseError ? error.code : String(error);
    }
  },

  /** Closes while a search runs. Gives the code that the search ends with. */
  async closeDuringSearch(kb: number, text: string) {
    const search = opened[kb]!.search(text);
    opened[kb]!.close();
    return search.then(
      () => "answered",
      (error: KnowledgeBaseError) => error.code,
    );
  },

  /** What an agent gets for a filter: fragments, or the message to correct it. */
  filter: (kb: number, text: string, filter: Filter) =>
    opened[kb]!.search(text, { filter }).then(
      (hits) => hits.map((hit) => hit.fragment),
      (error: KnowledgeBaseError) => `${error.code}: ${error.message}`,
    ),
  attributes: (kb: number) => opened[kb]!.attributes(),
  read: (kb: number, reference: string) => opened[kb]!.read(reference),
  documents: (kb: number) => opened[kb]!.documents(),
  close: (kb: number) => opened[kb]!.close(),

  replay(request: ReplayRequest) {
    const worker = new Worker("test/replay-worker.js");
    return new Promise<Report[]>((resolve, reject) => {
      worker.onerror = (event) => reject(new Error(event.message));
      worker.onmessage = ({ data }) =>
        data.error ? reject(new Error(data.error)) : resolve(data.reports);
      worker.postMessage(request);
    }).finally(() => worker.terminate());
  },

  /** Says whether a request to another site leaves the page. */
  leave: (address: string) =>
    fetch(address).then(
      () => true,
      () => false,
    ),
};

export type Harness = typeof harness;
Object.assign(window, { harness });
