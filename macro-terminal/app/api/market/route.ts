import { guard } from "@/server/auth";
import { marketProvider } from "@/server/market";
export async function GET(request: Request) {
  const rejected = guard(request);
  if (rejected) return rejected;
  return Response.json({ quotes: await marketProvider.getSnapshot() });
}
