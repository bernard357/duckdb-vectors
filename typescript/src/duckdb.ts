/** Starts DuckDB-Wasm from the files of the site. Runs in the worker of the SDK. */
import { AsyncDuckDB, VoidLogger } from "@duckdb/duckdb-wasm";

import type { Fetch } from "./embedder.ts";
import type { DuckDB } from "./engine.ts";
import { KnowledgeBaseError } from "./errors.ts";

export const ENGINE_FILES = {
  worker: "duckdb-browser-base.worker.js",
  module: "duckdb-base.wasm",
} as const;

/**
 * Fails when the site serves the module in a way that a browser refuses. DuckDB-Wasm
 * would wait for ever, without a word. It never ends when it finds nothing wrong.
 */
export async function checkModule(url: string, get: Fetch = fetch): Promise<never> {
  // A host may refuse this kind of request: that says nothing about the file.
  const response = await get(url, { method: "HEAD" }).catch(() => undefined);
  const type = response?.headers.get("Content-Type") ?? "none";
  // Browsers refuse a parameter too, such as `; charset=utf-8`.
  if (response?.ok && type.trim().toLowerCase() !== "application/wasm") {
    throw new Error(`${url} has the type ${type}, and it must be application/wasm`);
  }
  if (response?.status === 404) throw new Error(`${url} answered 404`);
  return new Promise(() => {});
}

export async function startDuckDB(address: string): Promise<DuckDB> {
  const base = address.endsWith("/") ? address : `${address}/`;
  const worker = new Worker(base + ENGINE_FILES.worker);
  const failed = new Promise<never>((_, reject) => {
    // DuckDB-Wasm says nothing to its caller when its worker cannot run.
    worker.addEventListener("error", (event) =>
      reject(new Error(event.message || `${ENGINE_FILES.worker} cannot be loaded`)),
    );
  });
  const module = base + ENGINE_FILES.module;
  const refused = checkModule(module);
  // Once the engine works, their errors have nobody to tell.
  for (const promise of [failed, refused]) promise.catch(() => {});
  const database = new AsyncDuckDB(new VoidLogger(), worker);
  try {
    await Promise.race([database.instantiate(module), failed, refused]);
  } catch (cause) {
    worker.terminate();
    const reason = cause instanceof Error ? cause.message : String(cause);
    throw new KnowledgeBaseError("start", `${base} does not start: ${reason}`, { cause });
  }
  return database;
}
