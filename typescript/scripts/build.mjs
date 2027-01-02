/** Builds the package in dist/: modules and types, the worker and the command. */
import { execFileSync } from "node:child_process";
import { rmSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

import { build } from "esbuild";

import { buildWorker } from "./worker.ts";

const root = path.resolve(import.meta.dirname, "..");
const compiler = path.join(
  path.dirname(createRequire(import.meta.url).resolve("typescript/package.json")),
  "bin/tsc",
);

rmSync(path.join(root, "dist"), { recursive: true, force: true });
// The modules of the web pages are checked without the types of Node.
for (const project of ["tsconfig.build.json", "tsconfig.node.json"]) {
  execFileSync(process.execPath, [compiler, "--project", project], {
    cwd: root,
    stdio: "inherit",
  });
}
await buildWorker(path.join(root, "dist"));
// The command runs in Node, with the packages that npm installs beside it.
await build({
  absWorkingDir: root,
  entryPoints: ["src/cli.ts"],
  outfile: "dist/cli.js",
  bundle: true,
  packages: "external",
  format: "esm",
  platform: "node",
  target: "node22",
  logLevel: "warning",
});
