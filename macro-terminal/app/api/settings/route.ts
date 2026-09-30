import { z } from "zod";
import { ASSETS, CATEGORIES } from "@/core/types";
import { guard } from "@/server/auth";
import { preferences, savePreferences } from "@/server/repository";
const word = z.string().trim().min(1).max(80);
const schema = z.object({
  threshold: z.number().int().min(0).max(100),
  keywords: z.array(word).max(50),
  rules: z
    .array(
      z.object({
        id: z.string().min(1).max(100),
        name: word,
        asset: z.enum(ASSETS).nullable(),
        minimumScore: z.number().int().min(0).max(100),
        categories: z.array(z.enum(CATEGORIES)).max(24),
        keywords: z.array(word).max(30),
        channels: z
          .array(z.enum(["browser", "telegram"]))
          .min(1)
          .max(2),
        enabled: z.boolean(),
      }),
    )
    .max(30),
});
export async function GET(request: Request) {
  const rejected = guard(request);
  if (rejected) return rejected;
  try {
    return Response.json(await preferences());
  } catch {
    return Response.json({ error: "Settings unavailable" }, { status: 503 });
  }
}
export async function PUT(request: Request) {
  const rejected = guard(request, true);
  if (rejected) return rejected;
  if (Number(request.headers.get("content-length") ?? 0) > 50000)
    return Response.json({ error: "Payload too large" }, { status: 413 });
  const parsed = schema.safeParse(await request.json().catch(() => null));
  if (!parsed.success)
    return Response.json({ error: "Invalid settings", details: parsed.error.flatten() }, { status: 400 });
  const data = { ...parsed.data, keywords: [...new Set(parsed.data.keywords.map((k) => k.toLowerCase()))] };
  try {
    await savePreferences(data);
    return Response.json(data);
  } catch {
    return Response.json({ error: "Could not save settings" }, { status: 503 });
  }
}
