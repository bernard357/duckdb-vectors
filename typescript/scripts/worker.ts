/** The worker in one file, and the licences of what others made in it. */
import { mkdir, readdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";

import { build } from "esbuild";

const ROOT = path.resolve(import.meta.dirname, "..");
/** Licences of the packages that do not hold their own. */
const MISSING: Record<string, string> = {
  "@duckdb/duckdb-wasm": path.join(ROOT, "licenses", "duckdb-wasm.txt"),
};

/** Writes `worker.js`, and `LICENSES.txt` for the packages that it contains. */
export async function buildWorker(output: string): Promise<void> {
  const { metafile } = await build({
    absWorkingDir: ROOT,
    entryPoints: ["src/worker.ts"],
    outfile: path.join(output, "worker.js"),
    bundle: true,
    minify: true,
    format: "iife",
    platform: "browser",
    target: "es2022",
    legalComments: "eof",
    logLevel: "warning",
    metafile: true,
  });
  const packages = new Set<string>();
  for (const { inputs } of Object.values(metafile.outputs)) {
    for (const [file, { bytesInOutput }] of Object.entries(inputs)) {
      const folder = /^.*node_modules\/(?:@[^/]+\/)?[^/]+/.exec(file)?.[0];
      if (folder && bytesInOutput > 0) packages.add(folder);
    }
  }
  const licences = await Promise.all([...packages].sort().map(licence));
  await mkdir(output, { recursive: true });
  await writeFile(path.join(output, "LICENSES.txt"), licences.join("\n"));
}

async function licence(folder: string): Promise<string> {
  const root = path.join(ROOT, folder);
  const about = JSON.parse(await readFile(path.join(root, "package.json"), "utf8"));
  const files = (await readdir(root))
    .filter((name) => /^(licen[cs]e|notice|copying|copyright)/i.test(name))
    .map((name) => path.join(root, name));
  if (files.length === 0) {
    const kept = MISSING[about.name];
    if (!kept) throw new Error(`${about.name} holds no licence: add it to licenses/`);
    files.push(kept);
  }
  const texts = await Promise.all(files.sort().map((file) => readFile(file, "utf8")));
  const title = `${about.name} ${about.version} (${about.license})`;
  return [`${"=".repeat(78)}\n${title}\n`, ...texts].join("\n");
}
