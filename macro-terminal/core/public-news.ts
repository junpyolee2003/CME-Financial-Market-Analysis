import { z } from "zod";
import { ASSETS } from "./types";

export const PUBLIC_FEED_REFRESH_MS = 3000;
export const PUBLIC_SNAPSHOT_STALE_MS = 15 * 60 * 1000;
export const publicPostSchema = z
  .object({
    sourceId: z.enum(["WalterBloomberg", "FinancialJuice"]),
    messageId: z.string().regex(/^[1-9]\d{0,14}$/),
    label: z.string().trim().min(1).max(160),
    assets: z.array(z.enum(ASSETS)).max(12),
    context: z.string().trim().max(240),
  })
  .strict();
export const publicSnapshotSchema = z
  .object({
    version: z.literal(1),
    observedAt: z.iso.datetime(),
    discovery: z.literal("manual-public-web"),
    posts: z.array(publicPostSchema).min(1).max(30),
  })
  .strict()
  .superRefine((snapshot, ctx) => {
    const seen = new Set<string>();
    for (const post of snapshot.posts) {
      const id = `${post.sourceId}/${post.messageId}`;
      if (seen.has(id)) ctx.addIssue({ code: "custom", message: "Duplicate public post" });
      seen.add(id);
    }
    if (Date.parse(snapshot.observedAt) > Date.now() + 60_000)
      ctx.addIssue({ code: "custom", message: "Observation time cannot be in the future" });
  });
export type PublicPost = z.infer<typeof publicPostSchema>;
export type PublicSnapshot = z.infer<typeof publicSnapshotSchema>;
export function publicPostUrl(post: Pick<PublicPost, "sourceId" | "messageId">) {
  return `https://t.me/${post.sourceId}/${post.messageId}`;
}
