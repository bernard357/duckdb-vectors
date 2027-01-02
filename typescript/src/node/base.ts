/** What every tool shares: the settings, the model, and the file for one call. */
import { existsSync } from "node:fs";

import type { Database } from "../engine.ts";
import { KnowledgeBaseError } from "../errors.ts";
import { type Contents, examine, keywordsAreLate, KnowledgeBase } from "../knowledge-base.ts";
import type { Embedder } from "../types.ts";
import type { Settings } from "./manifest.ts";
import { openModel } from "./model.ts";
import { isWritable, loadExtension, openFile } from "./native.ts";
import { refreshKeywords, requireModel } from "./rows.ts";

/** A writer can come between the repair of the keyword index and the search. */
const ATTEMPTS = 3;

export class Base {
  readonly settings: Settings;
  #embedder: Promise<Embedder> | undefined;

  constructor(settings: Settings) {
    this.settings = settings;
  }

  /** The model, loaded by the first call that needs it. */
  embedder(): Promise<Embedder> {
    const { embeddings, modelsFolder } = this.settings;
    this.#embedder ??= openModel(embeddings, modelsFolder);
    // A model that was missing can come later.
    this.#embedder.catch(() => (this.#embedder = undefined));
    return this.#embedder;
  }

  /** Runs the steps on the file, and lets it go for the other programs. */
  async reading<T>(
    steps: (database: Database, contents: Contents) => Promise<T>,
  ): Promise<T> {
    const { database: path, lockTimeout } = this.settings;
    if (!existsSync(path)) throw noIndex();
    const database = await openFile(path, "read", lockTimeout);
    try {
      const contents = await examine(database).catch((error: unknown) => {
        const empty = error instanceof KnowledgeBaseError && error.code === "empty";
        throw empty ? noIndex() : error;
      });
      if ((await database.query("SELECT 1 FROM chunks LIMIT 1")).length === 0) throw noIndex();
      return await steps(database, contents);
    } finally {
      await database.close();
    }
  }

  /** As `reading`, with the search of the web pages. */
  async searching<T>(
    steps: (base: KnowledgeBase, database: Database) => Promise<T>,
  ): Promise<T> {
    const embedder = await this.embedder();
    for (let attempt = 1; ; attempt++) {
      await this.#repairKeywords();
      try {
        return await this.reading(async (database, contents) => {
          requireModel(this.settings.database, contents, embedder);
          await loadExtension(database, "fts");
          return steps(await KnowledgeBase.open(database, embedder), database);
        });
      } catch (error) {
        const late = error instanceof KnowledgeBaseError && error.code === "keyword-index";
        if (!late || attempt === ATTEMPTS) throw error;
      }
    }
  }

  async #repairKeywords(): Promise<void> {
    const late = await this.reading((database, { state }) => keywordsAreLate(database, state));
    if (!late) return;
    const { database: path, lockTimeout } = this.settings;
    if (!isWritable(path)) {
      throw new KnowledgeBaseError(
        "read-only",
        `the keyword index of ${path} is out of date, and the file cannot be written: ` +
          "index the folder again as its owner",
      );
    }
    const database = await openFile(path, "write", lockTimeout);
    try {
      await refreshKeywords(database, this.settings);
    } finally {
      await database.close();
    }
  }
}

export function noIndex(): KnowledgeBaseError {
  return new KnowledgeBaseError("empty", "there is no index yet: no document was indexed");
}
