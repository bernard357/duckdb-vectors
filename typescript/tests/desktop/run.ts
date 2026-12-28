/**
 * Checks the SDK in a packaged desktop application, without network.
 *
 *   node tests/desktop/run.ts --set <folder> --electron <folder> [--models <folder>]
 *
 * `--electron` is an unpacked archive of the releases of Electron. The application is
 * packaged by hand, as the documentation of Electron describes: a copy of this folder,
 * with the files of the application in its resources.
 */
import {
  constants,
  cp,
  mkdir,
  mkdtemp,
  readFile,
  realpath,
  rename,
  rm,
  writeFile,
} from "node:fs/promises";
import http from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { parseArgs } from "node:util";

import { build } from "esbuild";
import playwright, { type ElectronApplication, type Page } from "playwright-core";

import type { Harness } from "../browser/page.ts";
import { tooLong } from "../browser/pauses.ts";
import {
  type Layout,
  LAYOUTS,
  listCorpora,
  modelsFolder,
  prepareSite,
} from "../browser/site.ts";
import type { Expected } from "../replay.ts";

declare const harness: Harness;
/** In the main process of the application. */
declare const outside: string[];

const { values } = parseArgs({
  options: {
    set: { type: "string" },
    electron: { type: "string" },
    models: { type: "string" },
  },
});
if (!values.set || !values.electron) throw new Error("--set and --electron are needed");
const set = path.resolve(values.set);
const electron = path.resolve(values.electron);

const corpora = await listCorpora(set);
const [first, second] = corpora as [string, string];
const expected: Expected = JSON.parse(
  await readFile(path.join(set, first, "expected.json"), "utf8"),
);
const questions = expected.cases.filter((one) => one.filter === null);

const problems: string[] = [];
/** A site that answers every page, if the network lets a request reach it. */
let reached = 0;
const elsewhere = http.createServer((_, response) => {
  reached += 1;
  response.writeHead(204, { "Access-Control-Allow-Origin": "*" }).end();
});
await new Promise<void>((ready) => elsewhere.listen(0, "127.0.0.1", ready));
const work = await realpath(await mkdtemp(path.join(tmpdir(), "desktop-")));
try {
  const { program, resources } = await packageApplication();
  const { ELECTRON_RUN_AS_NODE: _, ...env } = process.env;
  const application = await playwright._electron.launch({
    executablePath: program,
    env: env as Record<string, string>,
  });
  try {
    const loaded = await application.evaluate(({ app }) => app.getAppPath());
    if (path.relative(path.join(resources, "app"), loaded)) {
      problems.push(`the application runs from ${loaded}`);
    }
    const page = await application.firstWindow();
    page.setDefaultTimeout(120_000);
    for (const layout of LAYOUTS) await check(application, page, layout);
  } finally {
    await application.close();
  }
} finally {
  elsewhere.close();
  // Windows keeps the files of a program for a moment after its end.
  await rm(work, { recursive: true, force: true, maxRetries: 10, retryDelay: 500 });
}
for (const problem of problems) console.error(`FAILED ${problem}`);
process.exitCode = problems.length ? 1 : 0;

/** Gives the program to start, and the folder where Electron finds the application. */
async function packageApplication(): Promise<{ program: string; resources: string }> {
  // A space, as in the folders where applications are installed.
  const target = path.join(work, "SDK check");
  const mode = constants.COPYFILE_FICLONE;
  await cp(electron, target, { recursive: true, verbatimSymlinks: true, mode });
  const mac = process.platform === "darwin";
  const contents = path.join(target, "Electron.app", "Contents");
  const resources = mac ? path.join(contents, "Resources") : path.join(target, "resources");
  let program = path.join(contents, "MacOS", "Electron");
  if (!mac) {
    const suffix = process.platform === "win32" ? ".exe" : "";
    program = path.join(target, `SDK check${suffix}`);
    await rename(path.join(target, `electron${suffix}`), program);
  }

  const app = path.join(resources, "app");
  await mkdir(app);
  const main = { name: "sdk-check", version: "1.0.0", main: "main.js" };
  await writeFile(path.join(app, "package.json"), JSON.stringify(main));
  await build({
    entryPoints: [path.join(import.meta.dirname, "main.js")],
    outdir: app,
    bundle: true,
    format: "cjs",
    platform: "node",
    external: ["electron"],
    logLevel: "warning",
  });
  const site = path.join(app, "site");
  await mkdir(site);
  const database = path.join(set, first, "kb.duckdb");
  await prepareSite(site, database, modelsFolder(values.models));
  await cp(set, path.join(site, "set"), { recursive: true });
  return { program, resources };
}

async function check(
  application: ElectronApplication,
  page: Page,
  layout: Layout,
): Promise<void> {
  const say = (problem: string) => problems.push(`${layout}: ${problem}`);
  const onError = (error: Error) => say(error.message);
  page.on("pageerror", onError);
  await page.goto(`sdk://${layout}/`);
  await page.evaluate(() => harness.watch());
  const open = (database: string) =>
    page.evaluate((database) => harness.open(database, "knowledge/model/"), database);
  const ask = (kb: number, text: string) =>
    page.evaluate(([kb, text, topK]) => harness.search(kb, text, topK), [
      kb,
      text,
      expected.top_k,
    ] as const);

  const openMs = await open("knowledge/knowledge.duckdb");
  const times: number[] = [];
  for (const one of questions) {
    const { milliseconds, fragments } = await ask(0, one.query);
    times.push(milliseconds);
    // The replay below tells a near tie from an error, when an order differs.
    if (!one.results.length !== !fragments.length) say(`no answer to ${one.query}`);
  }
  const text = questions[0]!.query;
  const [cited = ""] = (await ask(0, text)).fragments;
  const reading = await page.evaluate((cited) => harness.read(0, cited), cited);
  if (!reading.text || reading.fragment !== cited) say(`cannot read ${cited}`);

  // A second knowledge base, then the first one again, given by its bytes.
  await open(`set/${second}/kb.duckdb`);
  await ask(1, text);
  await page.evaluate((file) => harness.openBytes(file), `set/${first}/kb.duckdb`);
  const [byAddress, byBytes] = [await ask(0, text), await ask(2, text)];
  if (!cited || byAddress.fragments.join() !== byBytes.fragments.join()) {
    say(`by its bytes: ${byBytes.fragments}`);
  }
  const pauses = await page.evaluate(() => harness.pauses());
  for (const one of tooLong(pauses, [])) {
    say(`the page stopped for ${one.milliseconds} ms during ${one.during}`);
  }
  const longest = await page.evaluate(() => harness.longestPause());

  const at = (folder: string) => `sdk://${layout}/${folder}/`;
  const reports = await page.evaluate((request) => harness.replay(request), {
    engine: at("knowledge/engine"),
    model: at("knowledge/model"),
    corpora: corpora.map((corpus) => at(`set/${corpus}`)),
  });
  for (const report of reports) report.failures.forEach(say);
  const sum = (key: "cases" | "nearTies") =>
    reports.reduce((total, report) => total + report[key], 0);
  if (!sum("cases")) say("the replay has no question");

  const requests = () => application.evaluate(() => outside);
  const left = await requests();
  if (left.length) say(`requests outside: ${left}`);
  if (layout === "files") {
    // No policy stops this request: it has to be seen, and the cut has to stop it.
    const { port } = elsewhere.address() as AddressInfo;
    const address = `http://127.0.0.1:${port}/`;
    const answered = await page.evaluate((to) => harness.leave(to), address);
    if (answered || reached) say("the network is not cut");
    if (!(await requests()).includes(address)) say("a request outside is not recorded");
  }
  page.off("pageerror", onError);

  times.sort((a, b) => a - b);
  const versions = await application.evaluate(() => process.versions);
  console.log(
    JSON.stringify({
      application: `Electron ${versions["electron"]}, ${process.platform}`,
      layout,
      questions: sum("cases"),
      nearTies: sum("nearTies"),
      lowestCosine: Math.min(...reports.map((report) => report.lowestCosine)),
      openMs: Math.round(openMs),
      medianSearchMs: Math.round(times[Math.floor(times.length / 2)]!),
      slowestSearchMs: Math.round(times.at(-1)!),
      longestPauseMs: Math.round(longest),
    }),
  );
}
