import "dotenv/config";
import { spawn, execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync } from "node:fs";
import net from "node:net";
const webPort = 3002,
  servicePort = 3101;
const env = {
  ...process.env,
  NODE_ENV: "development",
  NEWS_SOURCE: "telegram",
  PROCESSING_BACKEND: "local",
  LOCAL_INGEST_TOKEN: randomBytes(32).toString("hex"),
  LOCAL_SERVICE_PORT: String(servicePort),
  APP_ORIGIN: `http://localhost:${webPort}`,
};
const children = [];
let stopping = false;
async function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  // Let PGlite checkpoint and remove its PostgreSQL lock before terminating processes.
  const dbChild = children[0];
  if (dbChild?.connected && dbChild.exitCode === null) {
    await new Promise((resolve) => {
      const timeout = setTimeout(() => {
        console.error("DB shutdown timed out; forcing termination after 30 seconds");
        resolve();
      }, 30000);
      dbChild.once("exit", () => {
        clearTimeout(timeout);
        resolve();
      });
      dbChild.send("shutdown", (error) => {
        if (error) {
          clearTimeout(timeout);
          resolve();
        }
      });
    });
  }
  for (const child of children) {
    if (child.exitCode !== null) continue;
    try {
      if (process.platform === "win32")
        execFileSync("taskkill", ["/PID", String(child.pid), "/T", "/F"], {
          stdio: "ignore",
          windowsHide: true,
        });
      else child.kill("SIGTERM");
    } catch {}
  }
  process.exit(code);
}
process.on("SIGINT", () => stop());
process.on("SIGTERM", () => stop());
process.on("message", (message) => {
  if (message === "shutdown") void stop();
});
function start(command, args) {
  const child = spawn(command, args, {
    env,
    stdio: ["inherit", "inherit", "inherit", "ipc"],
    windowsHide: true,
  });
  children.push(child);
  child.on("error", (error) => {
    console.error(error.message);
    stop(1);
  });
  child.on("exit", (code) => {
    if (!stopping) {
      console.error(`Local child stopped (${code}); stopping the launcher`);
      stop(code || 1);
    }
  });
  return child;
}
async function freePort(port) {
  await new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", () =>
      reject(new Error(`Port ${port} already in use; stop the previous local launcher first`)),
    );
    server.listen(port, "127.0.0.1", () => server.close(resolve));
  });
}
async function ready(url, headers = {}) {
  for (let n = 0; n < 120; n++) {
    try {
      const res = await fetch(url, { headers, signal: AbortSignal.timeout(1500) });
      if (res.ok) return;
    } catch {}
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error(`Service did not become ready: ${url}`);
}
try {
  if (!existsSync(".venv/Scripts/python.exe"))
    throw new Error("Missing .venv Python; install ingestion/requirements.txt first");
  await freePort(servicePort);
  await freePort(webPort);
  start(process.execPath, ["--import", "tsx", "scripts/local-service.ts"]);
  await ready(`http://127.0.0.1:${servicePort}/ready`, { authorization: `Bearer ${env.LOCAL_INGEST_TOKEN}` });
  start(process.execPath, [
    "node_modules/next/dist/bin/next",
    "dev",
    "--hostname",
    "127.0.0.1",
    "--port",
    String(webPort),
  ]);
  await ready(`http://127.0.0.1:${webPort}/api/status`);
  start(".venv/Scripts/python.exe", ["-u", "-m", "ingestion", "run"]);
  console.log(
    `\nREAL TELEGRAM LOCAL MODE — Redis disabled\nDashboard: http://localhost:${webPort}\nHealth: http://localhost:${webPort}/api/health/telegram\nWaiting for NEW channel posts. Ctrl+C stops all local services.\n`,
  );
} catch (error) {
  console.error(error.message);
  stop(1);
}
