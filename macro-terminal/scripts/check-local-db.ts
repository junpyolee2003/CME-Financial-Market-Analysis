import { acquireLocalDbLease, prepareLocalDb } from "@/server/local-db";
import { LocalStore } from "@/server/local-store";
const release = await acquireLocalDbLease();
try {
  const path = await prepareLocalDb();
  for (let pass = 1; pass <= 2; pass++) {
    const store = new LocalStore(path);
    await store.init();
    const rows = await store.database.query("SELECT count(*)::int AS count FROM local_events");
    console.info(JSON.stringify({ test: "disk DB initialize/reopen", pass, path, events: rows.rows }));
    await store.close();
  }
} catch (error) {
  console.error(error);
  process.exitCode = 1;
} finally {
  await release();
}
