/** A static host that records what it is asked, and what is asked elsewhere. */
import { open, stat } from "node:fs/promises";
import http from "node:http";
import type { AddressInfo } from "node:net";
import path from "node:path";

/** The strictest policy that the SDK supports (FR-020). */
export const POLICY = [
  "default-src 'none'",
  "script-src 'self' 'wasm-unsafe-eval'",
  "worker-src 'self'",
  "connect-src 'self'",
].join("; ");

export const TYPES: Record<string, string> = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".json": "application/json",
  ".wasm": "application/wasm",
};

export interface Host {
  address: string;
  /** Files served, with the bytes of each answer. */
  served: { url: string; file: string; bytes: number; partial: boolean }[];
  /** Files that do not exist. */
  missing: string[];
  /** Requests to other sites, which come here because this is also the proxy. */
  outside: string[];
  /** Files served with a wrong type, not found, or never answered. */
  spoiled: Map<string, "type" | "missing" | "silent">;
  /** Files replaced on the host. The browser may keep them, as on most hosts. */
  replaced: Map<string, string>;
  close(): void;
}

export async function startHost(
  folders: Record<string, string>,
  options: { ranges: boolean; policy: boolean; opaque?: boolean },
): Promise<Host> {
  /** `opaque` serves the JSON files as bytes, whose type says nothing. */
  const { ranges, policy, opaque = false } = options;
  const host: Host = {
    address: "",
    served: [],
    missing: [],
    outside: [],
    spoiled: new Map(),
    replaced: new Map(),
    close: () => {
      server.closeAllConnections();
      server.close();
    },
  };
  const server = http.createServer(async (request, response) => {
    // Playwright sends the requests to this host through the proxy too.
    const url = (request.url ?? "/").replace(host.address, "");
    if (!url.startsWith("/")) {
      host.outside.push(url);
      return response.writeHead(204, { "Access-Control-Allow-Origin": "*" }).end();
    }
    const headers: http.OutgoingHttpHeaders = { "Cache-Control": "no-store" };
    if (policy) headers["Content-Security-Policy"] = POLICY;
    const pathname = decodeURIComponent(new URL(url, "http://host").pathname);
    if (pathname === "/favicon.ico") return response.writeHead(204, headers).end();
    const [, folder = "", rest = ""] = /^\/([^/]*)\/?(.*)$/.exec(pathname) ?? [];
    const root = folders[folder];
    const replaced = host.replaced.get(pathname);
    if (replaced) headers["Cache-Control"] = "max-age=3600";
    const file =
      replaced ?? (root && path.join(root, path.normalize(`/${rest || "index.html"}`)));
    const size = file && (await stat(file).catch(() => undefined));
    const fault = host.spoiled.get(pathname);
    if (fault === "silent") return;
    if (fault === "missing") return response.writeHead(404, headers).end();
    if (!file || !size || !size.isFile()) {
      host.missing.push(pathname);
      return response.writeHead(404, headers).end();
    }
    headers["Content-Type"] = TYPES[path.extname(file)] ?? "application/octet-stream";
    if (opaque && file.endsWith(".json")) {
      headers["Content-Type"] = "application/octet-stream";
    }
    if (fault === "type") headers["Content-Type"] = "text/plain";
    if (request.method === "HEAD") return response.writeHead(200, headers).end();
    const range = ranges && /^bytes=(\d+)-(\d+)$/.exec(request.headers.range ?? "");
    const start = range ? Number(range[1]) : 0;
    const end = range ? Math.min(Number(range[2]), size.size - 1) : size.size - 1;
    if (range) headers["Content-Range"] = `bytes ${start}-${end}/${size.size}`;
    const bytes = Buffer.alloc(end - start + 1);
    const handle = await open(file);
    await handle.read(bytes, 0, bytes.length, start);
    await handle.close();
    host.served.push({ url: pathname, file, bytes: bytes.length, partial: !!range });
    headers["Content-Length"] = bytes.length;
    response.writeHead(range ? 206 : 200, headers).end(bytes);
  });
  // An address in https would come as a tunnel: it is recorded, then refused.
  server.on("connect", (request, socket) => {
    host.outside.push(request.url ?? "");
    socket.end("HTTP/1.1 403 Forbidden\r\n\r\n");
  });
  await new Promise<void>((ready) => server.listen(0, "127.0.0.1", ready));
  host.address = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  return host;
}
