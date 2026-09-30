import { expect, it } from "vitest";
import { mkdtemp, writeFile, readFile, rm, mkdir, chmod, stat } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { prepareLocalDb, acquireLocalDbLease, localDbPath } from "@/server/local-db";
import { LocalStore } from "@/server/local-store";
it("uses app data outside the synced project", () => {
  expect(localDbPath()).toContain("macro-terminal");
  if (!process.env.LOCAL_DB_DIR) expect(localDbPath()).not.toContain("OneDrive");
});
it("preserves legacy files and never overwrites existing target", async () => {
  const root = await mkdtemp(join(tmpdir(), "macro-db-migration-test-"));
  try {
    const old = join(root, "legacy"),
      target = join(root, "db");
    await mkdir(old);
    await writeFile(join(old, "marker"), "original");
    if (process.platform === "win32") await chmod(old, 0o500);
    await prepareLocalDb(target, old);
    expect((await stat(target)).mode & 0o200).not.toBe(0);
    expect(await readFile(join(target, "marker"), "utf8")).toBe("original");
    await writeFile(join(target, "marker"), "newer");
    await prepareLocalDb(target, old);
    expect(await readFile(join(target, "marker"), "utf8")).toBe("newer");
    expect(await readFile(join(old, "marker"), "utf8")).toBe("original");
    await chmod(old, 0o700);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});
it("prevents a second database service and releases lease cleanly", async () => {
  const release = await acquireLocalDbLease(3109);
  try {
    await expect(acquireLocalDbLease(3109)).rejects.toThrow("already in use");
  } finally {
    await release();
  }
  const reopened = await acquireLocalDbLease(3109);
  await reopened();
});
it("initializes, closes, and reopens a persistent disk database", async () => {
  const root = await mkdtemp(join(tmpdir(), "macro-db-reopen-test-"));
  try {
    const store = new LocalStore(join(root, "db"));
    await store.init();
    await store.savePreferences({ threshold: 73, keywords: [], rules: [] });
    await store.close();
    const reopened = new LocalStore(join(root, "db"));
    await reopened.init();
    expect((await reopened.preferences()).threshold).toBe(73);
    await reopened.close();
  } finally {
    await rm(root, { recursive: true, force: true });
  }
}, 30000);
