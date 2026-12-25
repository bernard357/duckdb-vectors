/** The page of the browser tests. The test drives it with `window.harness`. */
import { openKnowledgeBase, type ReadableKnowledgeBase } from "../../src/index.ts";
import type { Report } from "../replay.ts";
import type { ReplayRequest } from "./replay-worker.ts";

const opened: ReadableKnowledgeBase[] = [];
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
  async open(database: string, model: string, worker = "sdk/worker.js") {
    const started = performance.now();
    opened.push(await openKnowledgeBase({ database, model, engine: "engine/", worker }));
    return performance.now() - started;
  },

  async search(kb: number, text: string, topK: number) {
    const started = performance.now();
    const hits = await opened[kb]!.search(text, { topK });
    const milliseconds = performance.now() - started;
    return { milliseconds, fragments: hits.map((hit) => hit.fragment) };
  },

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
