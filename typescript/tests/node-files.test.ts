// Source: specs/203-typescript-notes/spec.md
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync } from "node:fs";
import { symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";

import { isInside, markdownFiles, posix, real, replaceFile } from "../src/node/files.ts";

test("files are found, named and replaced [FR-010]", async (t) => {
  const root = realpathSync.native(mkdtempSync(path.join(tmpdir(), "files-")));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const at = (...steps: string[]) => path.join(root, ...steps);
  mkdirSync(at("a", "b"), { recursive: true });
  for (const name of ["a/b/2.md", "a/1.markdown", "a-b.MD", "a/no.txt", "a/.md"]) {
    writeFileSync(at(...name.split("/")), name);
  }

  // By folder and then by name, and not by the whole path.
  const found = markdownFiles(root).map((one) => posix(root, one));
  assert.deepEqual(found, ["a/1.markdown", "a/b/2.md", "a-b.MD"]);

  assert.equal(isInside(at("a"), root), true);
  assert.equal(isInside(at("..a"), root), true);
  assert.equal(isInside(path.dirname(root), root), false);
  assert.equal(real(at("new", "file.md")), at("new", "file.md"));

  replaceFile(at("a", "b", "2.md"), "new");
  assert.equal(readFileSync(at("a", "b", "2.md"), "utf8"), "new");
  assert.deepEqual(readdirSync(at("a", "b")), ["2.md"]);

  await t.test("a link leads to its file [FR-010]", { skip: process.platform === "win32" }, () => {
    symlinkSync(at("a", "1.markdown"), at("link.md"));
    replaceFile(at("link.md"), "through");
    assert.equal(readFileSync(at("a", "1.markdown"), "utf8"), "through");
    assert.equal(real(at("link.md")), at("a", "1.markdown"));
  });
});
