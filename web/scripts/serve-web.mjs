import { createReadStream } from "node:fs";
import { stat } from "node:fs/promises";
import { createServer } from "node:http";
import { extname, join, normalize, resolve, sep } from "node:path";

const root = resolve(process.argv[2] ?? "dist");
const port = Number(process.argv[3] ?? 8090);
const host = process.env.HOST ?? "127.0.0.1";

const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".svg": "image/svg+xml",
  ".ico": "image/x-icon",
  ".ttf": "font/ttf",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".map": "application/json; charset=utf-8",
};

async function isFile(path) {
  try {
    return (await stat(path)).isFile();
  } catch {
    return false;
  }
}

function send(res, path, status = 200) {
  const type = TYPES[extname(path).toLowerCase()] ?? "application/octet-stream";
  const immutable = path.includes(`${sep}_expo${sep}`) || path.includes(`${sep}assets${sep}`);
  res.writeHead(status, {
    "Content-Type": type,
    "Cache-Control": immutable ? "public, max-age=31536000, immutable" : "no-cache",
    "X-Content-Type-Options": "nosniff",
  });
  createReadStream(path).pipe(res);
}

createServer(async (req, res) => {
  const url = new URL(req.url ?? "/", "http://localhost");
  const decoded = decodeURIComponent(url.pathname);
  const candidate = normalize(join(root, decoded));
  if (candidate !== root && !candidate.startsWith(root + sep)) {
    res.writeHead(400).end("Bad path");
    return;
  }
  if (await isFile(candidate)) {
    send(res, candidate);
    return;
  }
  if (await isFile(`${candidate}.html`)) {
    send(res, `${candidate}.html`);
    return;
  }
  if (extname(decoded)) {
    res.writeHead(404).end("Not found");
    return;
  }
  send(res, join(root, "index.html"));
}).listen(port, host, () => {
  console.log(`RecallShield web: http://localhost:${port}`);
});
