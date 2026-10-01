import { spawn } from "node:child_process";
import { createServer } from "node:http";
const required = ["DATABASE_URL", "TELEGRAM_API_ID", "TELEGRAM_API_HASH", "TELEGRAM_SESSION"];
for (const key of required) if (!process.env[key]) throw new Error(`Missing Railway variable: ${key}`);
if (process.env.NEWS_SOURCE !== "telegram" || process.env.PROCESSING_BACKEND !== "postgres")
  throw new Error("Railway worker requires telegram/postgres mode");
if (!process.env.TELEGRAM_SESSION.startsWith("/data/telegram/"))
  throw new Error("TELEGRAM_SESSION must be /data/telegram/<name>.session");
const loginMode = process.env.TELEGRAM_LOGIN_MODE === "1";
const children = [];
let stopping = false;
async function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  for (const child of children) if (child.exitCode === null) child.kill("SIGTERM");
  await Promise.all(
    children.map((child) =>
      child.exitCode !== null
        ? Promise.resolve()
        : new Promise((resolve) => {
            const timer = setTimeout(() => {
              child.kill("SIGKILL");
              resolve();
            }, 20000);
            child.once("exit", () => {
              clearTimeout(timer);
              resolve();
            });
          }),
    ),
  );
  server.close();
  process.exit(code);
}
function start(command, args) {
  const child = spawn(command, args, { stdio: "inherit", env: process.env });
  children.push(child);
  child.on("error", (e) => {
    console.error("Worker child could not start", e.name);
    void stop(1);
  });
  child.on("exit", (code) => {
    if (!stopping) {
      console.error(`Worker component stopped (${code}); supervisor exiting for Railway restart`);
      void stop(code || 1);
    }
  });
}
// Deployment readiness, NOT a claim that Telegram is authenticated or receiving.
const server = createServer((req, res) => {
  if (req.url !== "/health/ready") {
    res.writeHead(404).end();
    return;
  }
  res
    .writeHead(stopping ? 503 : 200, { "content-type": "application/json" })
    .end(JSON.stringify({ ready: !stopping, mode: loginMode ? "awaiting-login" : "worker" }));
});
server.listen(Number(process.env.PORT ?? 8080), "0.0.0.0");
process.on("SIGTERM", () => void stop());
process.on("SIGINT", () => void stop());
if (loginMode) {
  console.info(
    "LOGIN MODE: receiver is OFFLINE. Use Railway SSH: python -m ingestion login. Then set TELEGRAM_LOGIN_MODE=0 and redeploy.",
  );
} else {
  start(process.execPath, ["--import", "tsx", "workers/postgres.ts"]);
  start("python", ["-u", "-m", "ingestion", "run"]);
}
