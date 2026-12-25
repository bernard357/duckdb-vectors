/** Replays the conformance set with the parts of the SDK, in a worker of the test. */
import { startDuckDB } from "../../src/duckdb.ts";
import { StaticEmbedder } from "../../src/embedder.ts";
import { Engine } from "../../src/engine.ts";
import { type Expected, replayReads, replaySearches, type Report } from "../replay.ts";

export interface ReplayRequest {
  engine: string;
  model: string;
  corpora: string[];
}

self.onmessage = async ({ data }: MessageEvent<ReplayRequest>) => {
  try {
    const [duckdb, embedder] = await Promise.all([
      startDuckDB(data.engine),
      StaticEmbedder.open(data.model),
    ]);
    const engine = await Engine.start(duckdb);
    const reports: Report[] = [];
    for (const corpus of data.corpora) {
      const expected: Expected = await (await fetch(`${corpus}expected.json`)).json();
      const bytes = await (await fetch(`${corpus}kb.duckdb`)).arrayBuffer();
      const database = await engine.attach(new Uint8Array(bytes));
      const report = await replaySearches(database, embedder, expected);
      report.failures.push(...(await replayReads(database, expected)));
      reports.push(report);
      await database.close();
    }
    self.postMessage({ reports });
  } catch (error) {
    self.postMessage({ error: String(error) });
  }
};
