import { guard } from "@/server/auth";
import { listEvents } from "@/server/repository";
import { ASSETS } from "@/core/types";
export const dynamic = "force-dynamic";
export async function GET(request: Request) {
  const rejected = guard(request);
  if (rejected) return rejected;
  const url = new URL(request.url),
    asset = url.searchParams.get("asset") ?? undefined;
  const cursor = url.searchParams.get("cursor") ?? undefined;
  const minimum = Number(url.searchParams.get("minimum") ?? 0);
  if (
    (asset && !ASSETS.some((a) => a === asset)) ||
    !Number.isFinite(minimum) ||
    minimum < 0 ||
    minimum > 100 ||
    (cursor && !Number.isFinite(Date.parse(cursor)))
  )
    return Response.json({ error: "Invalid filter" }, { status: 400 });
  try {
    return Response.json(
      { events: await listEvents({ q: url.searchParams.get("q") ?? undefined, asset, minimum, cursor }) },
      { headers: { "Cache-Control": "no-store" } },
    );
  } catch {
    return Response.json({ error: "Database unavailable" }, { status: 503 });
  }
}
