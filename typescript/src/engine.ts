/**
 * One DuckDB-Wasm for several knowledge bases.
 *
 * The engine opens a database in memory, and attaches each file to it,
 * read-only and under its own name. A file has its own connection, so that a
 * name such as `chunks`, and the keyword search stored in the file, are its own.
 */
import { KnowledgeBaseError } from "./errors.ts";

export type Row = Record<string, unknown>;
type MaybePromise<T> = T | Promise<T>;

interface Table {
  toArray(): { toJSON(): Row }[];
}

interface Statement {
  query(...params: unknown[]): MaybePromise<Table>;
  close(): MaybePromise<void>;
}

interface Connection {
  query(sql: string): MaybePromise<Table>;
  prepare(sql: string): MaybePromise<Statement>;
  close(): MaybePromise<void>;
}

/** What the SDK needs of DuckDB-Wasm, in a page or, for the tests, in Node. */
export interface DuckDB {
  open(config: { path: string }): MaybePromise<void>;
  connect(): MaybePromise<Connection>;
  registerFileBuffer(name: string, bytes: Uint8Array): MaybePromise<void>;
  dropFile(name: string): MaybePromise<unknown>;
}

/** A file of the engine, which answers from its own tables. */
export interface Database {
  /** Each `?` of the query takes a parameter, never a part of the text. */
  query(sql: string, params?: readonly unknown[]): Promise<Row[]>;
  close(): Promise<void>;
}

export class Engine {
  readonly #duckdb: DuckDB;
  readonly #main: Connection;
  #opened = 0;

  private constructor(duckdb: DuckDB, main: Connection) {
    this.#duckdb = duckdb;
    this.#main = main;
  }

  static async start(duckdb: DuckDB): Promise<Engine> {
    await duckdb.open({ path: ":memory:" });
    return new Engine(duckdb, await duckdb.connect());
  }

  /** Attaches a database file. DuckDB may take the bytes, so give it a copy. */
  async attach(bytes: Uint8Array): Promise<Database> {
    if (new TextDecoder().decode(bytes.subarray(8, 12)) !== "DUCK") {
      throw new KnowledgeBaseError(
        "start",
        "What was given as the database is not a DuckDB file: check its address or its bytes",
      );
    }
    // A name is never used twice: a file being closed cannot meet a new one.
    const name = `kb${++this.#opened}`;
    const file = `${name}.duckdb`;
    await this.#duckdb.registerFileBuffer(file, bytes);
    try {
      await this.#main.query(`ATTACH '${file}' AS ${name} (READ_ONLY)`);
    } catch (error) {
      await this.#duckdb.dropFile(file);
      throw unreadable(error);
    }
    let connection: Connection | undefined;
    const close = async () => {
      const closing = connection;
      connection = undefined;
      await closing?.close();
      await this.#main.query(`DETACH ${name}`);
      await this.#duckdb.dropFile(file);
    };
    try {
      connection = await this.#duckdb.connect();
      await connection.query(`USE ${name}`);
    } catch (error) {
      await close();
      throw error;
    }
    return {
      async query(sql, params) {
        if (!connection) {
          throw new KnowledgeBaseError("closed", "This knowledge base is closed.");
        }
        return run(connection, sql, params);
      },
      async close() {
        if (connection) await close();
      },
    };
  }
}

/** A file that DuckDB refuses: cut, or in the format of another release. */
export function unreadable(cause: unknown): KnowledgeBaseError {
  const reason = cause instanceof Error ? cause.message : String(cause);
  return /version number/.test(reason)
    ? new KnowledgeBaseError(
        "newer",
        `DuckDB-Wasm cannot read the format of the database, upgrade the SDK: ${reason}`,
        { cause },
      )
    : new KnowledgeBaseError(
        "schema",
        "The database cannot be read, build it again with the duckdb-vectors " +
          `Python package: ${reason}`,
        { cause },
      );
}

async function run(
  connection: Connection,
  sql: string,
  params?: readonly unknown[],
): Promise<Row[]> {
  if (!params) return rows(await connection.query(sql));
  const statement = await connection.prepare(sql);
  try {
    return rows(await statement.query(...params));
  } finally {
    await statement.close();
  }
}

function rows(table: Table): Row[] {
  return table.toArray().map((row) => row.toJSON());
}
