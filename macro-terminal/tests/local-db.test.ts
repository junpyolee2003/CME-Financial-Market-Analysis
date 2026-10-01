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
    await store.ingest({
      channelName: "WalterBloomberg",
      telegramMessageId: 103,
      text: "U.K. 30-YEAR GILT YIELD HIGHEST SINCE 1998",
      publishedAt: "2026-10-01T00:00:00Z",
      receivedAt: "2026-10-01T00:00:01Z",
      messageUrl: "https://t.me/WalterBloomberg/103",
    });
    await store.close();
    const reopened = new LocalStore(join(root, "db"));
    await reopened.init();
    expect((await reopened.preferences()).threshold).toBe(73);
    expect((await reopened.checkpoints()).WalterBloomberg).toMatchObject({
      lastProcessedMessageId: "103",
      lastReceivedAt: "2026-10-01T00:00:01.000Z",
    });
    expect((await reopened.events())[0].eventType).toBe("UK_GILT_RATES");
    await reopened.close();
  } finally {
    await rm(root, { recursive: true, force: true });
  }
}, 30000);
