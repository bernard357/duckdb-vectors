/** The conformance set, built by the Python package without any model. */
import { execFile } from "node:child_process";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { after } from "node:test";
import { promisify } from "node:util";

const ROOT = path.resolve(import.meta.dirname, "../..");

export interface ConformanceSet {
  json(file: string): Promise<any>;
  bytes(file: string): Promise<Uint8Array>;
  path(file: string): string;
}

let built: Promise<ConformanceSet> | undefined;

/** Builds the set once for a test file, and removes it after the tests. */
export function conformanceSet(): Promise<ConformanceSet> {
  return (built ??= build());
}

async function build(): Promise<ConformanceSet> {
  const folder = await mkdtemp(path.join(tmpdir(), "conformance-"));
  after(() => rm(folder, { recursive: true, force: true }));
  const script = ["python", "-m", "scripts.make_conformance_set"];
  await promisify(execFile)(
    "uv",
    ["run", ...script, "--embeddings", "hashing", "--output", folder],
    { cwd: ROOT, env: { ...process.env, UV_NO_SYNC: "1" } },
  );
  return {
    json: async (file) =>
      JSON.parse(await readFile(path.join(folder, file), "utf8")),
    bytes: async (file) => new Uint8Array(await readFile(path.join(folder, file))),
    path: (file) => path.join(folder, file),
  };
}
