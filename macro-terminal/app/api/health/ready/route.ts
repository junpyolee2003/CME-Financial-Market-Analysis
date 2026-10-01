import { db } from "@/server/db";
import { isPostgres } from "@/server/env";
export const dynamic = "force-dynamic";
export async function GET() {
  try {
    if (isPostgres()) await db().workerHealth.count();
    return Response.json({ ready: true }, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return Response.json({ ready: false, reason: "Database/migrations unavailable" }, { status: 503 });
  }
}
