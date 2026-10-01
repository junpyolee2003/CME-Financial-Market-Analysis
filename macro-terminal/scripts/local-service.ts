import { createServer } from "node:http";
import { timingSafeEqual } from "node:crypto";
import { acquireLocalDbLease, prepareLocalDb } from "@/server/local-db";
import { LocalStore } from "@/server/local-store";
if (process.env.PROCESSING_BACKEND !== "local" || process.env.NEWS_SOURCE !== "telegram")
  throw new Error("Explicit local Telegram mode required");
const token = process.env.LOCAL_INGEST_TOKEN ?? "";
if (token.length < 32) throw new Error("Local service token required (provided by launcher)");
const releaseDb = await acquireLocalDbLease();
const store = new LocalStore(await prepareLocalDb());
try {
  await store.init();
} catch (error) {
  console.error("PGlite initialization failed; existing data preserved. No fallback.", error);
  await releaseDb();
  process.exit(1);
}
let health: unknown = null;
const server = createServer(async (req, res) => {
  const a = Buffer.from(req.headers.authorization ?? ""),
    b = Buffer.from(`Bearer ${token}`);
  if (a.length !== b.length || !timingSafeEqual(a, b)) {
    res.writeHead(401).end();
    return;
  }
  try {
    let text = "";
    for await (const chunk of req) {
      text += chunk.toString();
      if (Buffer.byteLength(text) > 100000) throw new Error("Payload too large");
    }
    const body = text ? JSON.parse(text) : undefined;
    let result: unknown;
    const url = new URL(req.url!, "http://127.0.0.1");
    if (req.method === "GET" && url.pathname === "/ready") result = { ready: true };
    else if (req.method === "POST" && url.pathname === "/ingest") result = await store.ingest(body);
    else if (req.method === "POST" && url.pathname === "/checkpoints") result = await store.checkpoints();
    else if (req.method === "POST" && url.pathname === "/heartbeat") {
      health = body;
      result = { ok: true };
    } else if (req.method === "GET" && url.pathname === "/heartbeat")
      result = { raw: health ? JSON.stringify(health) : null, worker: true };
    else if (req.method === "POST" && url.pathname === "/events") result = await store.events(body);
    else if (url.pathname === "/preferences" && req.method === "GET") result = await store.preferences();
    else if (url.pathname === "/preferences" && req.method === "POST") {
      await store.savePreferences(body);
      result = { ok: true };
    } else if (url.pathname === "/pushed" && req.method === "POST") {
      await store.pushed(body.ids);
      result = { ok: true };
    } else if (url.pathname === "/analytics" && req.method === "GET") result = await store.analytics();
    else {
      res.writeHead(404).end();
      return;
    }
    res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(result));
  } catch (error) {
    console.error("Local service request failed", error instanceof Error ? error.message : "unknown");
    res
      .writeHead(500)
      .end(JSON.stringify({ error: "Local processing failed; payload retained by ingestion" }));
  }
});
let busy = false;
const timer = setInterval(async () => {
  if (busy) return;
  busy = true;
  try {
    await store.dispatchTelegram();
  } catch {
    console.error("Local alert dispatch failed");
  } finally {
    busy = false;
  }
}, 1000);
server.listen(Number(process.env.LOCAL_SERVICE_PORT ?? 3101), "127.0.0.1", () =>
  console.info("Local DB processor ready; Redis disabled; waiting for real Telegram updates"),
);
let stopping = false;
async function shutdown() {
  if (stopping) return;
  stopping = true;
  clearInterval(timer);
  await new Promise<void>((resolve) => {
    server.close(() => resolve());
    server.closeIdleConnections();
  });
  while (busy) await new Promise((resolve) => setTimeout(resolve, 50));
  await store.close();
  await releaseDb();
  console.info("Local DB closed cleanly");
  process.exit();
}
process.once("SIGTERM", () => void shutdown());
process.once("SIGINT", () => void shutdown());

process.on("message", (message) => {
  if (message === "shutdown") void shutdown();
});
