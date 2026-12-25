/** The side of the page: it starts the worker, and matches calls and answers. */
import { KnowledgeBaseError } from "./errors.ts";
import type { Answer, Call, Commands } from "./messages.ts";
import type { Embedder, KnowledgeBase, OpenOptions } from "./types.ts";

const TIMEOUT = 60_000;
/** A longer delay would end at once. */
const LONGEST_DELAY = 2 ** 31 - 1;

/** Who waits for an answer: an opened knowledge base, or one being opened. */
type Owner = object;

interface Waiting {
  owner: Owner;
  command: keyof Commands;
  resolve(value: unknown): void;
  reject(error: Error): void;
}

/** One worker and its engine, for the knowledge bases that name the same files. */
class Runtime {
  static readonly #running = new Map<string, Runtime>();

  static get(worker: string, engine: string): Runtime {
    const key = `${worker} ${engine}`;
    let runtime = Runtime.#running.get(key);
    if (!runtime) {
      runtime = new Runtime(key, worker);
      Runtime.#running.set(key, runtime);
    }
    return runtime;
  }

  readonly #key: string;
  readonly #worker: Worker;
  readonly #waiting = new Map<number, Waiting>();
  readonly #owners = new Set<Owner>();
  /** Openings that nobody waits for: their database is freed when it comes. */
  readonly #abandoned = new Set<number>();
  #calls = 0;
  #works = false;

  private constructor(key: string, address: string) {
    this.#key = key;
    try {
      this.#worker = new Worker(address);
    } catch (cause) {
      const message = `The worker ${address} is refused: ${cause}`;
      throw new KnowledgeBaseError("start", message, { cause });
    }
    this.#worker.onmessage = ({ data }: MessageEvent<Answer>) => this.#settle(data);
    this.#worker.onerror = (event) => {
      event.preventDefault?.();
      const reason = event.message || "it cannot be loaded";
      this.#stop(new KnowledgeBaseError("start", `The worker ${address}: ${reason}`));
    };
  }

  join(owner: Owner): void {
    this.#owners.add(owner);
  }

  /** The last one to leave ends the worker, and frees the memory. */
  leave(owner: Owner, reason = closed()): void {
    if (!this.#owners.delete(owner)) return;
    if (this.#owners.size === 0) this.#stop(reason);
    for (const [id, waiting] of this.#waiting) {
      if (waiting.owner !== owner) continue;
      this.#waiting.delete(id);
      if (waiting.command === "open") this.#abandoned.add(id);
      waiting.reject(reason);
    }
  }

  /** Ends an opening that lasts too long. */
  expire(owner: Owner, reason: KnowledgeBaseError): void {
    // An engine that has never worked may never start: the next opening gets a
    // new one, and those that wait for this one keep their own limit.
    if (!this.#works) this.#retire();
    this.leave(owner, reason);
  }

  call<Name extends keyof Commands>(
    owner: Owner,
    command: Name,
    args: Parameters<Commands[Name]>,
    transfer: ArrayBuffer[] = [],
  ): ReturnType<Commands[Name]> {
    const answer = new Promise((resolve, reject) => {
      if (!this.#owners.has(owner)) {
        throw closed();
      }
      const id = ++this.#calls;
      this.#waiting.set(id, { owner, command, resolve, reject });
      this.#post({ id, command, args }, transfer);
    });
    return answer as ReturnType<Commands[Name]>;
  }

  /** Frees a database in a worker that others still use. Nobody waits for it. */
  release(kb: number): void {
    if (this.#owners.size > 0) {
      this.#post({ id: ++this.#calls, command: "close", args: [kb] });
    }
  }

  #post(call: Call, transfer: ArrayBuffer[] = []): void {
    this.#worker.postMessage(call, transfer);
  }

  #settle(answer: Answer): void {
    const waiting = this.#waiting.get(answer.id);
    this.#waiting.delete(answer.id);
    const abandoned = this.#abandoned.delete(answer.id);
    if ("value" in answer) {
      this.#works = true;
      if (abandoned) this.release(answer.value as number);
      return waiting?.resolve(answer.value);
    }
    const { code, message } = answer.error;
    waiting?.reject(new KnowledgeBaseError(code, message));
  }

  #retire(): void {
    if (Runtime.#running.get(this.#key) === this) Runtime.#running.delete(this.#key);
  }

  #stop(error: Error): void {
    this.#worker.terminate();
    this.#retire();
    this.#owners.clear();
    const waiting = [...this.#waiting.values()];
    this.#waiting.clear();
    for (const { reject } of waiting) reject(error);
  }
}

function closed(): KnowledgeBaseError {
  return new KnowledgeBaseError("closed", "This knowledge base is closed.");
}

/** Opens a file built by the Python package. It is never written. */
export async function openKnowledgeBase(files: OpenOptions): Promise<KnowledgeBase> {
  const { timeout = TIMEOUT } = files;
  const [database, model, engine, worker] = [
    typeof files.database === "string"
      ? absolute(files.database)
      : copyOf(files.database),
    typeof files.model === "string" ? absolute(files.model) : described(files.model),
    absolute(files.engine),
    absolute(files.worker),
  ];
  const runtime = Runtime.get(worker, engine);
  const owner: Owner = {};
  runtime.join(owner);
  const late = () =>
    runtime.expire(
      owner,
      new KnowledgeBaseError(
        "start",
        `${typeof database === "string" ? database : "The database"} did not open in ${timeout / 1000} seconds. Check that ` +
          `${engine} holds DuckDB-Wasm, with its .wasm file served as ` +
          "application/wasm, or give a longer timeout",
      ),
    );
  const timer = setTimeout(late, Math.min(timeout, LONGEST_DELAY));
  let kb: number;
  try {
    // The copy is given away, so there is one in memory and not two.
    const transfer = typeof database === "string" ? [] : [database.buffer];
    kb = await runtime.call(owner, "open", [{ database, model, engine }], transfer);
  } catch (error) {
    runtime.leave(owner);
    throw error;
  } finally {
    clearTimeout(timer);
  }
  let open = true;
  const embedder = typeof files.model === "string" ? undefined : files.model;
  let end: (reason: Error) => void;
  const ended = new Promise<never>((_, reject) => (end = reject));
  ended.catch(() => {}); // Nobody may be waiting.
  return {
    async search(text, options) {
      if (!embedder) return runtime.call(owner, "search", [kb, text, options]);
      if (!open) throw closed();
      // The model of the application may never answer: closing ends the wait.
      const embedding = await Promise.race([embed(embedder, text), ended]);
      return runtime.call(owner, "search", [kb, text, options, embedding]);
    },
    read: (reference, options) => runtime.call(owner, "read", [kb, reference, options]),
    documents: () => runtime.call(owner, "documents", [kb]),
    attributes: () => runtime.call(owner, "attributes", [kb]),
    close() {
      if (!open) return;
      open = false;
      end(closed());
      runtime.leave(owner);
      runtime.release(kb);
    },
  };
}

/** What the worker has to know of a model that stays in the page. */
function described(embedder: Embedder): Pick<Embedder, "model" | "dimensions"> {
  const { model, dimensions, embed } = embedder ?? {};
  if (
    typeof model !== "string" ||
    !Number.isInteger(dimensions) ||
    typeof embed !== "function"
  ) {
    throw new KnowledgeBaseError(
      "start",
      "The model is the address of its folder, or an object with `model`, " +
        "`dimensions` and `embed`",
    );
  }
  return { model, dimensions };
}

/** The vector of a text by the model of the application, once it is checked. */
async function embed(embedder: Embedder, text: string): Promise<number[]> {
  const { model, dimensions } = embedder;
  const vector: unknown[] = Array.from((await embedder.embed(text)) ?? []);
  if (vector.length === dimensions && vector.every(Number.isFinite)) {
    return vector as number[];
  }
  throw new KnowledgeBaseError(
    "dimensions",
    `The model ${model} must give a vector of ${dimensions} numbers, and gave ` +
      (vector.length === dimensions ? "other values" : `${vector.length} values`),
  );
}

/** The bytes given and no others: they can be a part of a larger memory. */
function copyOf(database: unknown): Uint8Array<ArrayBuffer> {
  // The class differs when the bytes come from another window.
  if (Object.prototype.toString.call(database) !== "[object Uint8Array]") {
    throw new KnowledgeBaseError(
      "start",
      "The database is the address of a file, or its bytes in a Uint8Array",
    );
  }
  // Not `slice`: the one of a `Buffer` of Node does not copy.
  return new Uint8Array(database as Uint8Array);
}

/** The worker would read a relative address from its own folder, not the page's. */
function absolute(address: string): string {
  try {
    return new URL(address, globalThis.document?.baseURI).href;
  } catch (cause) {
    throw new KnowledgeBaseError("start", `"${address}" is not an address`, { cause });
  }
}
