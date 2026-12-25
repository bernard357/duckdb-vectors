/** Starts DuckDB-Wasm from the files of the site. Runs in the worker of the SDK. */
import { AsyncDuckDB, VoidLogger } from "@duckdb/duckdb-wasm";

import type { DuckDB } from "./engine.ts";

export const ENGINE_FILES = {
  worker: "duckdb-browser-base.worker.js",
  module: "duckdb-base.wasm",
} as const;

export async function startDuckDB(address: string): Promise<DuckDB> {
  const base = address.endsWith("/") ? address : `${address}/`;
  const worker = new Worker(base + ENGINE_FILES.worker);
  const database = new AsyncDuckDB(new VoidLogger(), worker);
  await database.instantiate(base + ENGINE_FILES.module);
  return database;
}
