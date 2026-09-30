import { readFile, mkdir, writeFile, rename, unlink } from "node:fs/promises";
import { resolve, join } from "node:path";
import { randomUUID } from "node:crypto";
import { publicSnapshotSchema } from "@/core/public-news";

async function publish() {
  if (!process.argv[2]) throw new Error("Usage: npm run public:publish -- path/to/verified-snapshot.json");
  const input = JSON.parse(await readFile(resolve(process.argv[2]), "utf8"));
  const snapshot = publicSnapshotSchema.parse(input);
  const directory = join(process.cwd(), ".local");
  await mkdir(directory, { recursive: true });
  const temporary = join(directory, `public-news-${randomUUID()}.tmp`);
  try {
    await writeFile(temporary, `${JSON.stringify(snapshot, null, 2)}\n`, { flag: "wx" });
    await rename(temporary, join(directory, "public-news.json"));
  } finally {
    await unlink(temporary).catch(() => undefined);
  }
  console.info(
    `Published ${snapshot.posts.length} public post references. Observation: ${snapshot.observedAt}`,
  );
  console.info("Open /public-news. Existing browser tabs check this local snapshot every 3 seconds.");
  console.info("No Telegram scraping, source refresh, login, or external alerts were performed.");
}
publish().catch((error) => {
  console.error(error instanceof Error ? error.message : "Publish failed");
  process.exitCode = 1;
});
