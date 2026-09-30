import { isDemo } from "@/server/env";
import { demoStore } from "@/server/demo-store";
import { guard } from "@/server/auth";
export async function POST(request: Request) {
  const rejected = guard(request, true);
  if (rejected) return rejected;
  if (!isDemo()) return Response.json({ error: "Demo generator disabled in live mode" }, { status: 403 });
  return Response.json({ event: demoStore().generate() });
}
