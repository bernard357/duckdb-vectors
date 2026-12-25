// Source: specs/175-typescript-sdk/spec.md
import assert from "node:assert/strict";
import test from "node:test";
import { setTimeout } from "node:timers/promises";

import { checkModule } from "../src/duckdb.ts";

const url = "https://site.test/duckdb-base.wasm";
const served = (status: number, type: string) => async () =>
  new Response(null, { status, headers: { "Content-Type": type } });

test("a module that a browser would refuse is named at once [FR-004, FR-017]", async () => {
  await assert.rejects(checkModule(url, served(200, "text/plain")), /text\/plain/);
  const parameter = served(200, "application/wasm; charset=utf-8");
  await assert.rejects(checkModule(url, parameter), /charset/);
  await assert.rejects(checkModule(url, served(404, "text/html")), /answered 404/);
});

test("a module that may be right is left to the engine [FR-004]", async () => {
  const offline = () => Promise.reject(new TypeError("not supported"));
  for (const get of [
    served(200, "application/wasm"),
    served(200, "Application/WASM"),
    served(405, "text/html"),
    offline,
  ]) {
    const first = await Promise.race([checkModule(url, get), setTimeout(5, "waits")]);
    assert.equal(first, "waits");
  }
});
