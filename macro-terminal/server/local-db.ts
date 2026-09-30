import { cp, mkdir, access, rename, writeFile, unlink, chmod, readdir, lstat } from "node:fs/promises";
import { constants } from "node:fs";
import { join, resolve } from "node:path";
import { homedir } from "node:os";
import { randomUUID } from "node:crypto";
import { createServer } from "node:net";
export function localDbPath() {
  return resolve(
    process.env.LOCAL_DB_DIR ??
      join(process.env.LOCALAPPDATA ?? join(homedir(), ".local", "share"), "macro-terminal", "db"),
  );
}
async function exists(path: string) {
  try {
    await access(path);
    return true;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") return false;
    throw error;
  }
}
async function writableTree(path: string) {
  const info = await lstat(path);
  if (info.isSymbolicLink()) throw new Error(`Refusing linked DB path: ${path}`);
  // Windows ReadOnly directory attributes become non-writable POSIX mode bits
  // in PGlite NODEFS. fs.cp preserves them, so clear them on the local copy.
  await chmod(path, info.isDirectory() ? 0o700 : 0o600);
  if (info.isDirectory()) for (const name of await readdir(path)) await writableTree(join(path, name));
}
export async function prepareLocalDb(target = localDbPath(), legacy = resolve(".local/telegram-db")) {
  const parent = resolve(target, "..");
  await mkdir(parent, { recursive: true });
  const probe = join(parent, `.write-probe-${randomUUID()}`);
  await writeFile(probe, "permission check", { flag: "wx" });
  await unlink(probe);
  if (!(await exists(target)) && (await exists(legacy))) {
    const staging = `${target}.migration-${randomUUID()}`;
    console.info(`Copying existing DB from ${legacy} to ${target}; original is preserved`);
    await cp(legacy, staging, { recursive: true, errorOnExist: true, force: false });
    await rename(staging, target);
  }
  await mkdir(target, { recursive: true });
  if (process.platform === "win32") await writableTree(target);
  await access(target, constants.R_OK | constants.W_OK);
  console.info(`PGlite data directory: ${target}`);
  return target;
}
// OS-owned lease: no stale PID-file cleanup and automatically released after process exit.
// All local DB services share this lease, even when their HTTP port differs.
export async function acquireLocalDbLease(port = Number(process.env.LOCAL_DB_LOCK_PORT ?? 3103)) {
  const server = createServer();
  await new Promise<void>((resolve, reject) => {
    server.once("error", (error) =>
      reject(new Error(`Local DB is already in use or lease port ${port} is unavailable: ${error.message}`)),
    );
    server.listen(port, "127.0.0.1", () => resolve());
  });
  return () =>
    new Promise<void>((resolve, reject) => server.close((error) => (error ? reject(error) : resolve())));
}
