import { readFile } from "node:fs/promises";
import { join } from "node:path";
import initial from "@/data/public-news.initial.json";
import { publicSnapshotSchema } from "@/core/public-news";

export async function readPublicSnapshot() {
  try {
    const raw = await readFile(join(process.cwd(), ".local", "public-news.json"), "utf8");
    return publicSnapshotSchema.parse(JSON.parse(raw));
  } catch (error) {
    // A malformed or unreadable override is an error, not a reason to silently show an older snapshot.
    if (error instanceof Error && "code" in error && error.code === "ENOENT")
      return publicSnapshotSchema.parse(initial);
    throw error;
  }
}
