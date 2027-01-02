/** The DuckDB of Node: the file of a knowledge base, and the lock of its writers. */
import { accessSync, constants, existsSync, mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

import { DuckDBInstance, DuckDBInstanceCache } from "@duckdb/node-api";

import type { Database, Row } from "../engine.ts";
import { KnowledgeBaseError } from "../errors.ts";
import { statements, STATE, STORAGE_VERSION } from "./schema.ts";

/** One process never opens a file twice: DuckDB would not see its own lock. */
const files = new DuckDBInstanceCache();

const FIRST_DELAY = 10;
const MAX_DELAY = 200;

/** Another program has the file, or this one has it in the other mode. */
const HELD =
  /Could not set lock|different configuration than existing connections|Unique file handle conflict/;
/** Windows words a file in use as any file that cannot be opened. */
const UNREADABLE = process.platform === "win32" ? /Cannot open file/ : /(?!)/;

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

/** Tries again until nobody else has the file, or says who has it. */
async function whenFree<T>(path: string, timeout: number, open: () => Promise<T>): Promise<T> {
  const deadline = performance.now() + timeout * 1000;
  for (let delay = FIRST_DELAY; ; delay = Math.min(2 * delay, MAX_DELAY)) {
    try {
      return await open();
    } catch (error) {
      const reason = messageOf(error);
      const held = HELD.test(reason) || (UNREADABLE.test(reason) && existsSync(path));
      if (!held) throw error;
      const left = deadline - performance.now();
      if (left <= 0) {
        throw new KnowledgeBaseError(
          "busy",
          `${path} is locked by another process or connection; gave up after ` +
            `${timeout} s (raise DUCKDB_VECTORS_LOCK_TIMEOUT to wait longer): ${reason}`,
          { cause: error },
        );
      }
      await sleep(Math.min(delay, left));
    }
  }
}

async function connect(instance: DuckDBInstance): Promise<Database> {
  const connection = await instance.connect();
  return {
    async query(sql, params) {
      const reader = await connection.runAndReadAll(sql, params as (string | number)[]);
      return reader.getRowObjectsJS() as Row[];
    },
    async close() {
      connection.closeSync();
      instance.closeSync();
    },
  };
}

export type Mode = "read" | "write";

/** Whether the file can be written. DuckDB commits through a log file next to it. */
export function isWritable(path: string): boolean {
  try {
    for (const one of [path, dirname(path)]) accessSync(one, constants.W_OK);
    return true;
  } catch {
    return false;
  }
}

/** What this process holds alone: the system refuses a file to other processes only. */
const taken = new Set<string>();

function take(path: string): void {
  if (taken.has(path)) throw new Error("Could not set lock: this process has the file");
  taken.add(path);
}

/** Opens the file for one call: close it as soon as the call has its answer. */
export function openFile(path: string, mode: Mode, timeout: number): Promise<Database> {
  const write = mode === "write";
  return whenFree(path, timeout, async () => {
    if (write) take(path);
    let instance: DuckDBInstance | undefined;
    try {
      instance = await files.getOrCreateInstance(path, {
        access_mode: write ? "READ_WRITE" : "READ_ONLY",
      });
      const database = await connect(instance);
      return {
        query: database.query,
        async close() {
          await database.close();
          if (write) taken.delete(path);
        },
      };
    } catch (error) {
      instance?.closeSync();
      if (write) taken.delete(path);
      throw error;
    }
  });
}

/** Runs the steps in one transaction: a failure leaves the file as it was. */
export async function transaction<T>(database: Database, steps: () => Promise<T>): Promise<T> {
  await database.query("BEGIN TRANSACTION");
  try {
    const result = await steps();
    await database.query("COMMIT");
    return result;
  } catch (error) {
    await database.query("ROLLBACK").catch(() => {});
    throw error;
  }
}

/** Creates the file with the tables of the Python package, when it is missing. */
export async function createFile(path: string, width: number, timeout: number): Promise<void> {
  if (!existsSync(path)) {
    mkdirSync(dirname(path), { recursive: true });
    const memory = await connect(await DuckDBInstance.create(":memory:"));
    try {
      const quoted = path.replaceAll("'", "''");
      await memory.query(
        `ATTACH '${quoted}' AS created (STORAGE_VERSION '${STORAGE_VERSION}')`,
      );
      await memory.query("DETACH created");
    } finally {
      await memory.close();
    }
  }
  const database = await openFile(path, "write", timeout);
  try {
    const [found] = await database.query(
      `SELECT 1 AS found FROM duckdb_tables()
       WHERE database_name = current_database() AND table_name = 'chunks'`,
    );
    if (found) return;
    await transaction(database, async () => {
      for (const sql of statements(width)) await database.query(sql);
      for (const [key, value] of STATE) {
        await database.query("INSERT INTO index_state VALUES (?, ?)", [key, value]);
      }
    });
  } finally {
    await database.close();
  }
}

/** Loads an extension of DuckDB, from the machine or else from the network. */
export async function loadExtension(database: Database, name: string): Promise<void> {
  try {
    await database.query(`LOAD ${name}`).catch(async () => {
      await database.query(`INSTALL ${name}`);
      await database.query(`LOAD ${name}`);
    });
  } catch (cause) {
    const reason = messageOf(cause).split("\n")[0]!.trim();
    throw new KnowledgeBaseError(
      "extension",
      `the DuckDB extension '${name}' is missing, and it cannot be installed (${reason}). ` +
        "Without a network, copy the extensions from a connected machine to " +
        "~/.duckdb/extensions: see " +
        "https://bernard357.github.io/duckdb-vectors/setup-air-gapped-procedure",
      { cause },
    );
  }
}

/**
 * Takes the lock of the writers of a memory, and gives the function that frees it.
 *
 * It is a small DuckDB file: a second process cannot open it, in Node or in Python,
 * and the system frees it when the process dies. See `locks.py`.
 */
export async function takeLock(work: string, timeout: number): Promise<() => void> {
  const path = resolve(work, "memory.lock.duckdb");
  mkdirSync(work, { recursive: true });
  let instance: DuckDBInstance;
  try {
    instance = await whenFree(path, timeout, async () => {
      take(path);
      try {
        return await DuckDBInstance.create(path);
      } catch (error) {
        taken.delete(path);
        throw error;
      }
    });
  } catch (error) {
    if (!(error instanceof KnowledgeBaseError)) throw error;
    throw new KnowledgeBaseError(
      "busy",
      `another writer is at work, nothing is written: ${path} is held by another ` +
        `writer after ${timeout} s: call the tool again`,
      { cause: error },
    );
  }
  return () => {
    instance.closeSync();
    taken.delete(path);
  };
}
