/**
 * Checks the SDK in real browsers, with the model that built the conformance set.
 *
 *   node tests/browser/run.ts --set <folder> [--models <folder>] [browser…]
 *
 * The browsers are `chromium`, `firefox` and `webkit`, those of Playwright, or
 * `chrome`, the one of this computer. Each one runs twice: partial requests with
 * the policy of FR-020, then small files with no policy, so that a request to
 * another site would leave, and be recorded. The models are those of the cache of
 * the Python package, unless a folder of `fetch-models` is given.
 */
import { execFileSync } from "node:child_process";
import { mkdir, mkdtemp, readdir, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { parseArgs } from "node:util";
import { gzipSync } from "node:zlib";

import { build } from "esbuild";
import playwright, { type Browser } from "playwright-core";

import type { Filter } from "../../src/types.ts";
import type { Expected } from "../replay.ts";
import type { Harness } from "./page.ts";
import { type Pause, tooLong } from "./pauses.ts";
import { type Host, startHost } from "./server.ts";

declare const harness: Harness;

const FIRST_LOAD = 60_000_000;
const PER_QUESTION = 1_000_000;
const PACKAGE = path.resolve(import.meta.dirname, "../..");

const { values, positionals } = parseArgs({
  options: { set: { type: "string" }, models: { type: "string" } },
  allowPositionals: true,
});
if (!values.set) throw new Error("--set is needed");
const models =
  values.models ??
  process.env["FASTEMBED_CACHE_PATH"] ??
  path.join(tmpdir(), "fastembed_cache");
const set = path.resolve(values.set);
const browsers = positionals.length ? positionals : ["chromium", "firefox", "webkit"];

const corpora: string[] = [];
for (const name of (await readdir(set)).sort()) {
  const files = await readdir(path.join(set, name)).catch((): string[] => []);
  if (files.includes("kb.duckdb")) corpora.push(name);
}
const [first, second] = corpora as [string, string];
const expected: Expected = JSON.parse(
  await readFile(path.join(set, first, "expected.json"), "utf8"),
);
const questions = expected.cases.filter((one) => one.filter === null);

let readings = 0;
for (const corpus of corpora) {
  const file = path.join(set, corpus, "expected.json");
  readings += (JSON.parse(await readFile(file, "utf8")) as Expected).reads.length;
}

const site = await mkdtemp(path.join(tmpdir(), "site-"));
const problems: string[] = [];
/** The compressed size of the files already met. */
const known = new Map<string, number>();
try {
  await prepare();
  for (const name of browsers) {
    for (const layout of ["range", "files"] as const) {
      const say = (problem: string) => problems.push(`${name}, ${layout}: ${problem}`);
      try {
        await check(name, layout, say);
      } catch (error) {
        say(error instanceof Error ? error.message : String(error));
      }
    }
  }
} finally {
  await rm(site, { recursive: true, force: true });
}
for (const problem of problems) console.error(`FAILED ${problem}`);
process.exitCode = problems.length ? 1 : 0;

/** The first knowledge base is the one that the command prepared. */
function addressOf(corpus: string): string {
  return corpus === first ? "knowledge/knowledge.duckdb" : `set/${corpus}/kb.duckdb`;
}

async function prepare(): Promise<void> {
  // The files are those that a developer gets, from the command as it is published.
  for (const layout of ["range", "files"]) {
    const database = path.join(set, first, "kb.duckdb");
    const options = ["--model", path.resolve(models), "--layout", layout];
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

async function launch(name: string): Promise<Browser> {
  if (name === "chrome") return playwright.chromium.launch({ channel: "chrome" });
  if (name === "chromium" || name === "firefox" || name === "webkit") {
    return playwright[name].launch();
  }
  throw new Error("unknown browser");
}

async function check(
  name: string,
  layout: "range" | "files",
  say: (problem: string) => void,
): Promise<void> {
  const host = await startHost(
    {
      "": path.join(site, "page"),
      test: path.join(site, "test"),
      knowledge: path.join(site, layout, "knowledge"),
      set,
    },
    {
      ranges: layout === "range",
      policy: layout === "range",
      // Playwright keeps the text that WebKit receives, which stops the page during
      // the download of the tokenizer. WebKit alone does not: do not measure it.
      opaque: name === "webkit",
    },
  );
  const browser = await launch(name);
  try {
    const proxy = { server: host.address };
    const context = await browser.newContext({ proxy });
    // The same downloads without the SDK, to know whose pauses they are.
    const plain = await context.newPage();
    await plain.goto(host.address);
    await plain.evaluate(() => harness.watch());
    const control = await plain.evaluate((files) => harness.control(files), {
      engine: `${host.address}/knowledge/engine/duckdb-base.wasm`,
      tokenizer: `${host.address}/knowledge/model/tokenizer.json`,
    });
    if (control !== "done") say(`the page without the SDK: ${control}`);
    const without = await plain.evaluate(() => harness.pauses());
    await plain.close();
    host.served.length = 0;

    const page = await context.newPage();
    page.setDefaultTimeout(120_000);
    let faults = false; // The browser reports the faults made on purpose too.
    page.on("console", (line) => {
      // Firefox asks for an icon by itself, and the policy refuses it.
      const icon = line.text().includes(`${host.address}/favicon.ico`);
      if (line.type() === "error" && !faults && !icon) say(line.text());
    });
    page.on("pageerror", (error) => !faults && say(error.message));
    await page.goto(host.address);
    await page.evaluate(() => harness.watch());

    // A session, as an application has it.
    const open = (corpus: string, worker?: string) =>
      page.evaluate(
        ([database, worker]) => harness.open(database!, "knowledge/model/", worker),
        [addressOf(corpus), worker],
      );
    const failing: [string, number][] = [];
    const memory = [await rendererMemory(browser)];
    const opening = await open(first);
    const load = await size(host.served);
    const times: number[] = [];
    let heaviest = 0;
    const ask = async (kb: number, one: Expected["cases"][number]) => {
      const asked = host.served.length;
      const { milliseconds, fragments } = await page.evaluate(
        ([kb, text, topK]) => harness.search(kb, text, topK),
        [kb, one.query, expected.top_k] as const,
      );
      times.push(milliseconds);
      heaviest = Math.max(heaviest, await size(host.served.slice(asked)));
      return fragments;
    };
    for (const one of questions) {
      const fragments = (await ask(0, one)).join();
      const wanted = one.results.map((result) => result.fragment).join();
      // The replay below tells a near tie from an error, when an order differs.
      if (!wanted.length !== !fragments.length) say(`no answer to ${one.query}`);
    }
    // The reference of a hit is what an agent gives to read on.
    const [cited = ""] = await ask(0, questions[0]!);
    const reading = await page.evaluate((cited) => harness.read(0, cited), cited);
    if (!reading.text || reading.fragment !== cited) say(`cannot read ${cited}`);
    const listed = (await page.evaluate(() => harness.documents(0))).length;
    if (listed !== Object.keys(expected.documents).length) say(`${listed} documents`);
    const names = await page.evaluate(() => harness.attributes(0));
    if (JSON.stringify(names) !== JSON.stringify(expected.attributes)) {
      say(`other attributes: ${JSON.stringify(names)}`);
    }
    const narrow = (filter: Filter) =>
      page.evaluate(([text, filter]) => harness.filter(0, text, filter), [
        questions[0]!.query,
        filter,
      ] as const);
    const [locator, slug] = Object.entries(expected.documents)[0]!;
    const inside = await narrow({ locator });
    if (!inside.length || ![...inside].every((hit) => hit.startsWith(`${slug}#`))) {
      say(`a filter on ${locator} gives ${inside}`);
    }
    const wrong = await narrow({ audiance: "staff" });
    if (!/^filter: unknown attribute .*title/.test(String(wrong))) {
      say(`a wrong filter gives ${wrong}`);
    }
    memory.push(await rendererMemory(browser));

    // A second knowledge base: it loads nothing again but its own file.
    const before = host.served.length;
    await open(second);
    const added = host.served.slice(before).map((one) => one.url);
    if (added.join() !== `/set/${second}/kb.duckdb`) say(`loaded again: ${added}`);
    await ask(1, questions[0]!);
    memory.push(await rendererMemory(browser));
    const ended = await page.evaluate(
      (text) => harness.closeDuringSearch(0, text),
      questions[0]!.query,
    );
    if (ended !== "closed") say(`a search ended by close: ${ended}`);
    await ask(1, questions[0]!);
    const pause = await page.evaluate(() => harness.longestPause());
    const pauses = await page.evaluate(() => harness.pauses());
    // The same with an engine of its own, to see what sharing saves.
    await open(first, "knowledge/worker.js?other");
    await ask(2, questions[0]!);
    memory.push(await rendererMemory(browser));
    await page.evaluate(() => (harness.close(1), harness.close(2)));

    const reports = await page.evaluate((request) => harness.replay(request), {
      engine: `${host.address}/knowledge/engine/`,
      model: `${host.address}/knowledge/model/`,
      corpora: corpora.map((corpus) => `${host.address}/set/${corpus}/`),
    });
    for (const report of reports) report.failures.forEach(say);
    const sum = (key: "cases" | "nearTies") =>
      reports.reduce((total, report) => total + report[key], 0);

    if (host.outside.length) say(`requests outside: ${host.outside}`);
    if (host.missing.length) say(`missing files: ${host.missing}`);
    if (layout === "files") {
      // Without a policy, a request outside has to be seen, or the check is void.
      await page.evaluate(() => harness.leave("http://outside.test/"));
      if (!host.outside.length) say("a request outside is not recorded");
    }

    // What fails on a site, then the same page once the site is right.
    faults = true;
    const attempt = async (what: string, wanted: string, database = addressOf(first)) => {
      const got = await page.evaluate(
        ([database, timeout]) => harness.tryToOpen(database, timeout),
        [database, 5000] as const,
      );
      if (got !== wanted) say(`${what}: ${got}, not ${wanted}`);
    };
    const { files } = JSON.parse(
      await readFile(path.join(set, "refused", "expected.json"), "utf8"),
    );
    await open(first); // The files to refuse share its engine.
    for (const { file, error } of files) {
      await attempt(file, error ?? "opened", `set/refused/${file}`);
    }
    // The same file by its bytes, then a newer file at the address of a closed one.
    const kept = await page.evaluate((file) => harness.openBytes(file), addressOf(first));
    if (!kept) say("the bytes of the application have changed");
    const [byBytes, byAddress] = await page.evaluate(
      async ([text, topK]) => [
        (await harness.search(4, text, topK)).fragments.join(),
        (await harness.search(3, text, topK)).fragments.join(),
      ],
      [questions[0]!.query, expected.top_k] as const,
    );
    if (!byBytes || byBytes !== byAddress) say(`by its bytes: ${byBytes}`);
    await page.evaluate(() => (harness.close(3), harness.close(4)));
    for (const [i, corpus] of [first, second].entries()) {
      host.replaced.set("/set/current.duckdb", path.join(set, corpus, "kb.duckdb"));
      await page.evaluate(
        () => harness.open("set/current.duckdb", "knowledge/model/"),
      );
      const found = await page.evaluate((kb) => harness.documents(kb), 5 + i);
      const { documents }: Expected = JSON.parse(
        await readFile(path.join(set, corpus, "expected.json"), "utf8"),
      );
      if (found.some(({ locator }) => !(locator in documents))) {
        say(`the ${i ? "newer" : "first"} file of an address is not the one opened`);
      }
      await page.evaluate((kb) => harness.close(kb), 5 + i);
    }

    // Two at once: the parts that they share are loaded once.
    const together = host.served.length;
    await page.evaluate((files) => harness.openTogether(files), [
      addressOf(first),
      addressOf(second),
    ]);
    const urls = host.served.slice(together).map((one) => one.url);
    const twice = urls.filter((url, i) => urls.indexOf(url) !== i);
    if (!urls.length || twice.length) say(`loaded twice: ${twice}`);
    await page.evaluate(() => (harness.close(7), harness.close(8)));

    // A file that another model built, with the model of the application.
    const tagged: Expected = JSON.parse(
      await readFile(path.join(set, "tagged", "expected.json"), "utf8"),
    );
    const vectors = tagged.cases.map((one): [string, number[]] => [
      one.query,
      one.embedding,
    ]);
    const start = host.served.length;
    const openWith = (database: string) =>
      page.evaluate(
        ([database, vectors]) => harness.openWith(database, "other:model", vectors),
        [database, vectors] as const,
      );
    const own = await openWith("set/refused/other-model.duckdb");
    if (own !== "opened") say(`with the model of the application: ${own}`);
    const other = await openWith("set/tagged/kb.duckdb");
    if (other !== "model") say(`with a wrong model of the application: ${other}`);
    for (const one of tagged.cases.slice(0, 5)) {
      const { fragments } = await page.evaluate(
        ([text, topK]) => harness.search(9, text, topK),
        [one.query, tagged.top_k] as const,
      );
      const wanted = one.results.map((result) => result.fragment);
      if (fragments.join() !== wanted.join()) say(`own model: ${one.query}`);
    }
    const loaded = host.served.slice(start).filter(({ url }) => url.includes("/model/"));
    if (loaded.length) say("the model of the site is loaded for nothing");
    await page.evaluate(() => harness.close(9));
    for (const [address, fault] of [
      ["/knowledge/engine/duckdb-base.wasm", "type"],
      ["/knowledge/engine/duckdb-base.wasm", "missing"],
      ["/knowledge/engine/duckdb-base.wasm", "silent"],
      ["/knowledge/engine/duckdb-browser-base.worker.js", "missing"],
      ["/knowledge/model/tokenizer.json", "missing"],
      ["/knowledge/worker.js", "missing"],
      [`/${addressOf(first)}`, "missing"],
    ] as const) {
      host.spoiled.set(address, fault);
      const started = performance.now();
      await attempt(`${address}, ${fault}`, "start");
      failing.push([`${path.basename(address)} ${fault}`, performance.now() - started]);
      host.spoiled.clear();
      await attempt(`${address}, corrected`, "opened");
    }
    const [empty, one, two] = memory;
    if (empty !== undefined && two! - one! > (one! - empty) / 2) {
      say(`a second knowledge base takes ${two! - one!} MB`); // SC-007
    }
    for (const one of tooLong(pauses, without)) say(`the page stopped: ${told(one)}`);
    if (load > FIRST_LOAD) say(`the first load is ${megabytes(load)}`);
    if (heaviest > PER_QUESTION) say(`a question loads ${megabytes(heaviest)}`);

    times.sort((a, b) => a - b);
    console.log(
      JSON.stringify({
        browser: `${name} ${browser.version()}`,
        layout,
        questions: sum("cases"),
        readings,
        nearTies: sum("nearTies"),
        lowestCosine: Math.min(...reports.map((report) => report.lowestCosine)),
        openMs: Math.round(opening),
        medianSearchMs: Math.round(times[Math.floor(times.length / 2)]!),
        slowestSearchMs: Math.round(times.at(-1)!),
        longestPauseMs: Math.round(pause),
        pauses: pauses.map(told),
        pausesWithoutSdk: without.map(told),
        failedAfterMs: Object.fromEntries(
          failing.map(([what, milliseconds]) => [what, Math.round(milliseconds)]),
        ),
        firstLoad: megabytes(load),
        heaviestQuestion: megabytes(heaviest),
        memoryMB: memory.every((value) => value !== undefined)
          ? { page: memory[0], one: memory[1], two: memory[2], other: memory[3] }
          : undefined,
      }),
    );
  } finally {
    await browser.close();
    host.close();
  }
}

/** Such as "318 ms, 120 ms after open, by timer". */
function told({ seenBy, during, after, milliseconds }: Pause): string {
  return `${milliseconds} ms, ${after} ms after ${during}, by ${seenBy}`;
}

/** Bytes sent by a host that compresses, databases excluded (SC-003). */
async function size(served: Host["served"]): Promise<number> {
  let total = 0;
  for (const { file, bytes, partial } of served) {
    if (file.endsWith(".duckdb")) continue;
    // A partial answer is not compressed, and a table hardly is.
    total += partial || file.endsWith(".bin") ? bytes : await compressed(file);
  }
  return total;
}

async function compressed(file: string): Promise<number> {
  if (!known.has(file)) known.set(file, gzipSync(await readFile(file)).length);
  return known.get(file)!;
}

function megabytes(bytes: number): string {
  return `${(bytes / 1e6).toFixed(3)} MB`;
}

/** Memory of the page and its workers, in Chromium: they are one process. */
async function rendererMemory(browser: Browser): Promise<number | undefined> {
  if (browser.browserType().name() !== "chromium" || process.platform === "win32") {
    return undefined;
  }
  const session = await browser.newBrowserCDPSession();
  const { processInfo } = await session.send("SystemInfo.getProcessInfo");
  await session.detach();
  const pids = processInfo.filter((one) => one.type === "renderer").map((one) => one.id);
  const used = pids.map((pid) =>
    Number(execFileSync("ps", ["-o", "rss=", "-p", String(pid)], { encoding: "utf8" })),
  );
  return Math.round(Math.max(...used) / 1024);
}
