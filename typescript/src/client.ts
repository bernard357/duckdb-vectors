/** The side of the page: it starts the worker, and matches calls and answers. */
import { KnowledgeBaseError } from "./errors.ts";
import type { Answer, Call, Commands } from "./messages.ts";
import type { KnowledgeBase, OpenOptions, SearchHit, SearchOptions } from "./types.ts";

/** What this version opens: files of the site, by address. */
export type Files = Pick<OpenOptions, "engine" | "worker"> & {
  database: string;
  model: string;
};

/** What this version answers. */
export interface ReadableKnowledgeBase
  extends Pick<KnowledgeBase, "read" | "documents" | "close"> {
  search(text: string, options?: Omit<SearchOptions, "filter">): Promise<SearchHit[]>;
}

/** Who waits for an answer: an opened knowledge base, or one being opened. */
type Owner = object;

interface Waiting {
  owner: Owner;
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
  #calls = 0;

  private constructor(key: string, address: string) {
    this.#key = key;
    this.#worker = new Worker(address);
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
  leave(owner: Owner): void {
    if (!this.#owners.delete(owner)) return;
    const closed = new KnowledgeBaseError("closed", "This knowledge base is closed.");
    if (this.#owners.size === 0) this.#stop(closed);
    for (const [id, waiting] of this.#waiting) {
      if (waiting.owner !== owner) continue;
      this.#waiting.delete(id);
      waiting.reject(closed);
    }
  }

  call<Name extends keyof Commands>(
    owner: Owner,
    command: Name,
    ...args: Parameters<Commands[Name]>
  ): ReturnType<Commands[Name]> {
    const answer = new Promise((resolve, reject) => {
      if (!this.#owners.has(owner)) {
        throw new KnowledgeBaseError("closed", "This knowledge base is closed.");
      }
      const id = ++this.#calls;
      this.#waiting.set(id, { owner, resolve, reject });
      this.#post({ id, command, args });
    });
    return answer as ReturnType<Commands[Name]>;
  }

  /** Frees a database in a worker that others still use. Nobody waits for it. */
  release(kb: number): void {
    if (this.#owners.size > 0) {
      this.#post({ id: ++this.#calls, command: "close", args: [kb] });
    }
  }

  #post(call: Call): void {
    this.#worker.postMessage(call);
  }

  #settle(answer: Answer): void {
    const waiting = this.#waiting.get(answer.id);
    this.#waiting.delete(answer.id);
    if (!waiting) return;
    if ("value" in answer) return waiting.resolve(answer.value);
    const { code, message } = answer.error;
    waiting.reject(code ? new KnowledgeBaseError(code, message) : new Error(message));
  }

  #stop(error: Error): void {
    this.#worker.terminate();
    if (Runtime.#running.get(this.#key) === this) Runtime.#running.delete(this.#key);
    this.#owners.clear();
    const waiting = [...this.#waiting.values()];
    this.#waiting.clear();
    for (const { reject } of waiting) reject(error);
  }
}

/** Opens a file built by the Python package. It is never written. */
export async function openKnowledgeBase(files: Files): Promise<ReadableKnowledgeBase> {
  const engine = absolute(files.engine);
  const runtime = Runtime.get(absolute(files.worker), engine);
  const owner: Owner = {};
  runtime.join(owner);
  let kb: number;
  try {
    kb = await runtime.call(owner, "open", {
      database: absolute(files.database),
      model: absolute(files.model),
      engine,
    });
  } catch (error) {
    runtime.leave(owner);
    throw error;
  }
  let open = true;
  return {
    search: (text, options) => runtime.call(owner, "search", kb, text, options),
    read: (reference, options) => runtime.call(owner, "read", kb, reference, options),
    documents: () => runtime.call(owner, "documents", kb),
    close() {
      if (!open) return;
      open = false;
      runtime.leave(owner);
      runtime.release(kb);
    },
  };
}

/** The worker would read a relative address from its own folder, not the page's. */
function absolute(address: string): string {
  return new URL(address, globalThis.document?.baseURI).href;
}
