import { telegramHealth } from "@/server/telegram-health";
export const dynamic = "force-dynamic";
export async function GET() {
  const health = await telegramHealth();
  return Response.json(health, { headers: { "Cache-Control": "no-store" } });
}
