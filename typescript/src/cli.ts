#!/usr/bin/env node
/** `duckdb-vectors-site`: gathers in a folder the files that a page needs. */
import { realpathSync } from "node:fs";
import { copyFile, mkdir, readdir, readFile, rm, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { gzipSync } from "node:zlib";

import { ENGINE_FILES } from "./duckdb.ts";
import { Engine } from "./engine.ts";
import { inspect, KnowledgeBase } from "./knowledge-base.ts";
import {
  findLicence,
  findModel,
  type ModelOptions,
  type PreparedModel,
  prepareModel,
  RANGE_PART,
} from "./model-files.ts";
import { LAYOUT_FILE, TOKENIZER_FILES } from "./model-layout.ts";
import { nodeDuckDB } from "./node-duckdb.ts";

const USAGE = `Usage: duckdb-vectors-site DATABASE --model FOLDER --output FOLDER

Gathers in a folder the files that a web page needs to search a knowledge base.

  DATABASE               the file built by the duckdb-vectors Python package
  --model FOLDER         the folder written by "duckdb-vectors fetch-models"
  --output FOLDER        where to write: empty, or a former output
  --layout range|files   "files" for a host without partial requests (range)
  --max-file-size SIZE   size of the files of the model (20MB, or 64KB with files)
  --help                 this text`;

const DATABASE = "knowledge.duckdb";
const WORKER = "worker.js";
const LICENCES = "LICENSES.txt";
/** The first line of the licences: it tells a former output from other files. */
const MARK = "Licences of the files gathered by duckdb-vectors-site";
const KNOWN: string[] = [
  DATABASE,
  WORKER,
  LICENCES,
  ...Object.values(ENGINE_FILES).map((name) => `engine/${name}`),
  ...[LAYOUT_FILE, ...TOKENIZER_FILES].map((name) => `model/${name}`),
];
const TABLE = /^model\/table-\d{5,}\.bin$/;

interface Surroundings {
  /** The folder of the built worker and of its licences. */
  parts: string;
  say(line: string): void;
  /** For what is wrong. */
  warn(line: string): void;
}

interface Arguments extends Pick<ModelOptions, "layout" | "maxFileSize"> {
  database: string;
  models: string;
  output: string;
}

class UsageError extends Error {}

/** Gives the exit code: 0 done, 1 refused with nothing written, 2 wrong arguments. */
export async function main(args: string[], around: Surroundings): Promise<number> {
  try {
    const options = readArguments(args);
    if (options) await gather(options, around);
    else around.say(USAGE);
    return 0;
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    if (error instanceof UsageError) {
      around.warn(`${message}\n\n${USAGE}`);
      return 2;
    }
    around.warn(`error: ${message}`);
    return 1;
  }
}

function readArguments(args: string[]): Arguments | undefined {
  let parsed;
  try {
    parsed = parseArgs({
      args,
      allowPositionals: true,
      options: {
        model: { type: "string" },
        output: { type: "string" },
        layout: { type: "string", default: "range" },
        "max-file-size": { type: "string" },
        help: { type: "boolean" },
      },
    });
  } catch (error) {
    throw new UsageError((error as Error).message);
  }
  const { values, positionals } = parsed;
  if (values.help) return undefined;
  const [database] = positionals;
  if (!database || positionals.length > 1) throw new UsageError("Give one database.");
  if (!values.model) throw new UsageError("--model is needed.");
  if (!values.output) throw new UsageError("--output is needed.");
  const { layout } = values;
  if (layout !== "range" && layout !== "files") {
    throw new UsageError(`--layout is range or files, not ${layout}.`);
  }
  const size = values["max-file-size"];
  return {
    database,
    models: values.model,
    output: path.resolve(values.output),
    layout,
    ...(size === undefined ? {} : { maxFileSize: bytesOf(size) }),
  };
}

/** Units of 1,000: under the limit of a host, whichever units it counts in. */
function bytesOf(size: string): number {
  const [, count, unit = ""] = /^(\d+(?:\.\d+)?) *([KMG]?)B?$/i.exec(size) ?? [];
  const bytes = Math.floor(Number(count) * 1000 ** " KMG".indexOf(unit.toUpperCase() || " "));
  if (bytes >= 1) return bytes;
  throw new UsageError(`--max-file-size is a size such as 20MB, not ${size}.`);
}

async function gather(options: Arguments, { parts, say, warn }: Surroundings): Promise<void> {
  const { database, models, output } = options;
  // Everything that can be refused comes before the first file is written.
  const former = await formerOutput(output);
  const bytes = await readFile(database);
  const model = await check(bytes, options);
  const licence = await findLicence(models, model.layout.model);
  const worker = await readFile(path.join(parts, WORKER));
  const licences = await readFile(path.join(parts, LICENCES), "utf8");

  for (const file of former) await rm(path.join(output, file));
  const engine = path.join(output, "engine");
  await mkdir(engine, { recursive: true });
  // The licences first: an output that is interrupted can be written again.
  await writeFile(
    path.join(output, LICENCES),
    `${MARK}\n\n${licences}\n${"=".repeat(78)}\nModel ${model.layout.model}\n\n` +
      (licence ?? "No licence was found with the files of this model.\n"),
  );
  const { resolve } = createRequire(import.meta.url);
  for (const name of Object.values(ENGINE_FILES)) {
    await copyFile(resolve(`@duckdb/duckdb-wasm/dist/${name}`), path.join(engine, name));
  }
  await writeFile(path.join(output, WORKER), worker);
  await model.write(path.join(output, "model"));
  await writeFile(path.join(output, DATABASE), bytes);
  await report(options, model, say);
  if (licence === undefined) {
    warn(
      `\nNo licence of the model is in ${models}, and a site has to give it. ` +
        'Run "duckdb-vectors fetch-models", which gets it, then this command again.',
    );
  }
}

/** Opens the database as a page does, with the model that built it. */
async function check(
  bytes: Uint8Array,
  { models, layout, maxFileSize }: Arguments,
): Promise<PreparedModel> {
  const warn = console.warn;
  console.warn = () => {}; // DuckDB-Wasm says there which features Node lacks.
  try {
    const engine = await Engine.start(await nodeDuckDB());
    const database = await engine.attach(Uint8Array.from(bytes));
    const { model } = await inspect(database);
    if (!model) {
      throw new Error(
        "The database does not record its model: build it again with the " +
          "duckdb-vectors Python package",
      );
    }
    const source = await findModel(models, model);
    const prepared = await prepareModel(source, {
      model,
      layout,
      ...(maxFileSize === undefined ? {} : { maxFileSize }),
    });
    const { dimensions } = prepared.layout;
    await KnowledgeBase.open(database, { model, dimensions, embed: async () => [] });
    await database.close();
    return prepared;
  } finally {
    console.warn = warn;
  }
}

/** The files of a former output, to remove. Refuses a folder with anything else. */
async function formerOutput(output: string): Promise<string[]> {
  const files = await filesOf(output).catch((error): string[] => {
    if (error.code === "ENOENT") return [];
    throw error;
  });
  if (files.length === 0) return [];
  const other = files.find((file) => !KNOWN.includes(file) && !TABLE.test(file));
  if (other) throw new Error(`${output} holds ${other}: give an empty folder`);
  const licences = files.includes(LICENCES)
    ? await readFile(path.join(output, LICENCES), "utf8")
    : "";
  if (licences.startsWith(MARK)) return files;
  throw new Error(`${output} holds files of another origin: give an empty folder`);
}

async function filesOf(folder: string): Promise<string[]> {
  const found = await readdir(folder, { recursive: true, withFileTypes: true });
  return found
    .filter((one) => !one.isDirectory() && one.name !== ".DS_Store")
    .map((one) => path.relative(folder, path.join(one.parentPath, one.name)))
    .map((name) => name.replaceAll(path.sep, "/"))
    .sort();
}

async function report(
  { output, maxFileSize }: Arguments,
  { layout }: PreparedModel,
  say: (line: string) => void,
): Promise<void> {
  const above: string[] = [];
  let first = 0;
  const limit = maxFileSize ?? RANGE_PART;
  for (const file of await filesOf(output)) {
    const bytes = await readFile(path.join(output, file));
    if (bytes.length > limit) above.push(`  ${file}  ${size(bytes.length)}`);
    // What a page loads at the start, from a host that compresses.
    const later = file === LICENCES || file === DATABASE;
    if (later || (TABLE.test(file) && layout.access !== "whole")) continue;
    first += TABLE.test(file) ? bytes.length : gzipSync(bytes).length;
  }
  const base = path.basename(output);
  say(`${output} is ready. Serve it, and open it from a page, here beside the folder:

  openKnowledgeBase({
    database: "${base}/${DATABASE}",
    model: "${base}/model/",
    engine: "${base}/engine/",
    worker: "${base}/${WORKER}",
  });

First load: ${size(first)} compressed, and the database.`);
  if (above.length > 0) {
    say(`\nAbove ${size(limit)}, and in one piece: check that the host accepts them.`);
    above.forEach(say);
  }
}

function size(bytes: number): string {
  if (bytes < 1000) return `${bytes} B`;
  if (bytes < 1_000_000) return `${(bytes / 1000).toFixed(1)} KB`;
  return `${(bytes / 1_000_000).toFixed(1)} MB`;
}

// npm starts the command through a link.
const [, started] = process.argv;
if (started && realpathSync(started) === fileURLToPath(import.meta.url)) {
  process.exitCode = await main(process.argv.slice(2), {
    parts: import.meta.dirname,
    say: (line) => console.log(line),
    warn: (line) => console.error(line),
  });
}
