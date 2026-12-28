/** The site of the browser and desktop checks, from the command as it is published. */
import { execFileSync } from "node:child_process";
import { mkdir, readdir, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";

import { build } from "esbuild";

export const LAYOUTS = ["range", "files"] as const;
export type Layout = (typeof LAYOUTS)[number];

const PACKAGE = path.resolve(import.meta.dirname, "../..");

/** The folder given, or the cache of the Python package. */
export function modelsFolder(given: string | undefined): string {
  const cache = process.env["FASTEMBED_CACHE_PATH"];
  return path.resolve(given ?? cache ?? path.join(tmpdir(), "fastembed_cache"));
}

/** The names of the corpora of a conformance set. */
export async function listCorpora(set: string): Promise<string[]> {
  const corpora: string[] = [];
  for (const name of (await readdir(set)).sort()) {
    const files = await readdir(path.join(set, name)).catch((): string[] => []);
    if (files.includes("kb.duckdb")) corpora.push(name);
  }
  return corpora;
}

/** Writes the page, its workers, and the files of a knowledge base in each layout. */
export async function prepareSite(
  site: string,
  database: string,
  models: string,
): Promise<void> {
  // The files are those that a developer gets, from the command as it is published.
  for (const layout of LAYOUTS) {
    const options = ["--model", models, "--layout", layout];
    const output = ["--output", path.join(site, layout, "knowledge")];
    const command = path.join(PACKAGE, "dist", "cli.js");
    execFileSync(process.execPath, [command, database, ...options, ...output], {
      stdio: ["ignore", "ignore", "inherit"],
    });
  }
  await build({
    entryPoints: [
      "page.ts",
      "replay-worker.ts",
      "control-worker.ts",
      "ticker-worker.ts",
    ].map((name) => path.join(import.meta.dirname, name)),
    outdir: path.join(site, "test"),
    bundle: true,
    format: "iife",
    platform: "browser",
    logLevel: "warning",
  });
  await mkdir(path.join(site, "page"));
  await writeFile(
    path.join(site, "page", "index.html"),
    '<!doctype html><meta charset="utf-8"><title>Test</title>' +
      '<script src="test/page.js"></script>',
  );
}
