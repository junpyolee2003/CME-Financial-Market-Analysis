import { createHash } from "node:crypto";
import { readPublicSnapshot } from "@/server/public-news";
export const dynamic = "force-dynamic";
export const runtime = "nodejs";

// Deliberately public: this endpoint contains only curated public post references, never account data.
export async function GET(request: Request) {
  try {
    const snapshot = await readPublicSnapshot();
    const serialized = JSON.stringify(snapshot);
    const etag = `"${createHash("sha256").update(serialized).digest("hex")}"`;
    const headers = { "Cache-Control": "no-cache", ETag: etag };
    if (request.headers.get("if-none-match") === etag) return new Response(null, { status: 304, headers });
    return Response.json(snapshot, { headers });
  } catch {
    return Response.json({ error: "Public snapshot unavailable" }, { status: 503 });
  }
}
