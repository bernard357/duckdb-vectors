/**
 * The main process of a packaged application, with no server and no network.
 *
 * It gives the files of its own folder to its page: `sdk://range/` with partial
 * answers and the policy of FR-020, `sdk://files/` with neither.
 */
import { readFile } from "node:fs/promises";
import path from "node:path";

import { app, BrowserWindow, protocol, session } from "electron";

import { POLICY, TYPES } from "../browser/server.ts";

const SITE = path.join(app.getAppPath(), "site");
/** Requests to anything but the files of the application. The check reads them. */
globalThis.outside = [];

const privileges = { standard: true, secure: true, supportFetchAPI: true };
protocol.registerSchemesAsPrivileged([{ scheme: "sdk", privileges }]);
app.on("window-all-closed", () => app.quit());

app.whenReady().then(async () => {
  // Nothing answers at this proxy, so nothing leaves. Electron 45 lets requests pass
  // with `enableNetworkEmulation({ offline: true })`.
  await session.defaultSession.setProxy({
    proxyRules: "http://127.0.0.1:1",
    proxyBypassRules: "<-loopback>", // The addresses of this computer too.
  });
  session.defaultSession.webRequest.onBeforeRequest(({ url }, proceed) => {
    if (!/^(sdk|blob|data|devtools):/.test(url)) globalThis.outside.push(url);
    proceed({});
  });
  protocol.handle("sdk", answer);
  const window = new BrowserWindow({
    // As the guide says, for an agent that works while its window is hidden.
    webPreferences: { backgroundThrottling: false },
  });
  window.loadURL("sdk://range/");
});

async function answer(request) {
  const { hostname: layout, pathname } = new URL(request.url);
  const strict = layout === "range";
  const headers = strict ? { "Content-Security-Policy": POLICY } : {};
  const asked = path.normalize(decodeURIComponent(pathname));
  const folder = /^[\\/]knowledge[\\/]/.test(asked) ? path.join(SITE, layout) : SITE;
  const name = pathname === "/" ? "page/index.html" : asked;
  const bytes = await readFile(path.join(folder, name)).catch(() => undefined);
  if (!bytes) return new Response(null, { status: 404, headers });
  headers["Content-Type"] = TYPES[path.extname(name)] ?? "application/octet-stream";
  const range = strict && /^bytes=(\d+)-(\d+)$/.exec(request.headers.get("range") ?? "");
  if (!range) return new Response(bytes, { headers });
  const start = Number(range[1]);
  const end = Math.min(Number(range[2]), bytes.length - 1);
  headers["Content-Range"] = `bytes ${start}-${end}/${bytes.length}`;
  return new Response(bytes.subarray(start, end + 1), { status: 206, headers });
}
