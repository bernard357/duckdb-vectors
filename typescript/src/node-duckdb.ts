/** DuckDB-Wasm in Node, for the command and the tests: the SDK runs in a page. */
import { createRequire } from "node:module";

import type { DuckDB } from "./engine.ts";

const require = createRequire(import.meta.url);

export async function nodeDuckDB(): Promise<DuckDB> {
  const duckdb = require("@duckdb/duckdb-wasm/blocking");
  const mainModule = require.resolve("@duckdb/duckdb-wasm/dist/duckdb-base.wasm");
  const bundle = { mainModule, mainWorker: "" };
  const database = await duckdb.createDuckDB(
    { base: bundle, mvp: bundle, eh: bundle },
    new duckdb.VoidLogger(),
    duckdb.NODE_RUNTIME,
  );
  await database.instantiate(() => {});
  return database;
}
