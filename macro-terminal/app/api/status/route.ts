import { isDemo } from "@/server/env";
import { telegramHealth } from "@/server/telegram-health";
import { SOURCES } from "@/config/sources";
export const dynamic = "force-dynamic";
export async function GET() {
  if (isDemo())
    return Response.json({
      mode: "demo",
      worker: false,
      sources: Object.values(SOURCES).map((s) => ({
        source: s.name,
        state: "demo",
        lastCheck: null,
        detail: "Synthetic development headlines",
      })),
    });
  const health = await telegramHealth();
  return Response.json(
    {
      mode: "live",
      worker: health.worker,
      sources: Object.entries(SOURCES).map(([id, source]) => ({
        source: source.name,
        state: health.sources[id as keyof typeof health.sources] ? "connected" : "error",
        lastCheck: health.checkedAt,
        detail: health.reason,
      })),
    },
    { headers: { "Cache-Control": "no-store" } },
  );
}
