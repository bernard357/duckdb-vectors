/** Python and other processes, as writers of the same memory. */
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { after } from "node:test";

const ROOT = path.resolve(import.meta.dirname, "../..");

const folders: string[] = [];
after(() => {
  for (const folder of folders) rmSync(folder, { recursive: true, force: true });
});

/** A knowledge base with two documents, and an empty memory. */
export function newBase(memory = "memory:\n  write: true\n"): string {
  const root = realpathSync.native(mkdtempSync(path.join(tmpdir(), "memory-")));
  folders.push(root);
  mkdirSync(path.join(root, "pages"));
  writeFileSync(path.join(root, "pages/policy.md"), "# Policy\n\nThe policy of refunds.\n");
  writeFileSync(path.join(root, "pages/backup.md"), "# Backups\n\nBackups run at night.\n");
  const settings = `pages: pages\nembeddings: hashing\n${memory}`;
  writeFileSync(path.join(root, ".duckdb-vectors.yaml"), settings);
  return root;
}

export interface Peer {
  /** The answer of a tool, or `{ refused }`. */
  call(tool: string, given?: object): Promise<any>;
  close(): Promise<void>;
}

/** The MCP tools of the Python package, on the same files. */
export function python(root: string): Peer {
  const child = spawn("uv", ["run", "python", "-m", "scripts.memory_peer", root], {
    cwd: ROOT,
    env: { ...process.env, UV_NO_SYNC: "1" },
    stdio: ["pipe", "pipe", "ignore"],
  });
  const ended = new Promise<void>((resolve) => child.once("close", () => resolve()));
  const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
  return {
    async call(tool, given = {}) {
      child.stdin.write(`${JSON.stringify({ tool, arguments: given })}\n`);
      const { value, done } = await lines.next();
      if (done) throw new Error("the Python process stopped");
      const result = JSON.parse(value);
      return result.answer ?? result;
    },
    close() {
      child.stdin.end();
      return ended;
    },
  };
}
