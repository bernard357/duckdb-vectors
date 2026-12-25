/** The worker of the SDK: the model, the engine and the search never run in the page. */
import { startDuckDB } from "./duckdb.ts";
import { download, StaticEmbedder } from "./embedder.ts";
import { Engine } from "./engine.ts";
import { KnowledgeBaseError } from "./errors.ts";
import { KnowledgeBase } from "./knowledge-base.ts";
import type { Answer, Call, Commands } from "./messages.ts";
import type { Embedder } from "./types.ts";

let engine: Promise<Engine> | undefined;
const models = new Map<string, Promise<StaticEmbedder>>();
const opened = new Map<number, { kb: KnowledgeBase; close(): Promise<void> }>();
let last = 0;

/** One copy of a model for all the knowledge bases, and a new try after a failure. */
function loadModel(address: string): Promise<StaticEmbedder> {
  let model = models.get(address);
  if (!model) {
    model = StaticEmbedder.open(address);
    models.set(address, model);
    model.catch(() => models.delete(address));
  }
  return model;
}

/** The model of the application stays in the page: each search brings its vector. */
function outside({ model, dimensions }: Pick<Embedder, "model" | "dimensions">): Embedder {
  const embed = () => Promise.reject(new Error("the vector of the text is missing"));
  return { model, dimensions, embed };
}

async function load(address: string): Promise<Uint8Array<ArrayBuffer>> {
  // A browser may keep a file for days: ask the host whether there is a newer one.
  const response = await download(address, { cache: "no-cache" });
  return new Uint8Array(await response.arrayBuffer());
}

function find(id: number): KnowledgeBase {
  const found = opened.get(id);
  if (!found) throw new KnowledgeBaseError("closed", "This knowledge base is closed.");
  return found.kb;
}

const commands: Commands = {
  async open(files) {
    engine ??= startDuckDB(files.engine).then((duckdb) => Engine.start(duckdb));
    engine.catch(() => (engine = undefined));
    const [running, embedder, bytes] = await Promise.all([
      engine,
      typeof files.model === "string" ? loadModel(files.model) : outside(files.model),
      typeof files.database === "string" ? load(files.database) : files.database,
    ]);
    const database = await running.attach(bytes);
    try {
      const kb = await KnowledgeBase.open(database, embedder);
      opened.set(++last, { kb, close: () => database.close() });
      return last;
    } catch (error) {
      await database.close();
      throw error;
    }
  },
  async search(id, text, options, embedding) {
    return find(id).search(text, options, embedding);
  },
  async read(id, reference, options) {
    return find(id).read(reference, options);
  },
  async documents(id) {
    return find(id).documents();
  },
  async attributes(id) {
    return find(id).attributes();
  },
  async close(id) {
    const found = opened.get(id);
    opened.delete(id);
    await found?.close();
  },
};

self.onmessage = async ({ data }: MessageEvent<Call>) => {
  const { id, command, args } = data;
  let answer: Answer;
  try {
    const run = commands[command] as (...args: unknown[]) => Promise<unknown>;
    answer = { id, value: await run(...args) };
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    // Anything else is a failure of the engine, such as a lack of memory.
    const code = error instanceof KnowledgeBaseError ? error.code : "start";
    answer = { id, error: { code, message } };
  }
  self.postMessage(answer);
};
