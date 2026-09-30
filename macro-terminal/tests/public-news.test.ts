import { describe, expect, it } from "vitest";
import initial from "@/data/public-news.initial.json";
import { publicPostSchema, publicPostUrl, publicSnapshotSchema } from "@/core/public-news";

describe("public post references", () => {
  it("accepts the six observed posts without fabricated publication times", () => {
    const snapshot = publicSnapshotSchema.parse(initial);
    expect(snapshot.posts).toHaveLength(6);
    expect(snapshot.posts.every((post) => !("publishedAt" in post))).toBe(true);
    expect(new Set(snapshot.posts.map((post) => post.sourceId)).size).toBe(2);
  });
  it.each(["OtherChannel", "WalterBloomberg/../private", "https://attacker.example"])(
    "rejects another source: %s",
    (sourceId) => {
      expect(publicPostSchema.safeParse({ ...initial.posts[0], sourceId }).success).toBe(false);
    },
  );
  it.each(["0", "12/34", "<script>", "javascript:alert(1)", "1?embed=0"])(
    "rejects invalid message ID: %s",
    (messageId) => {
      expect(publicPostSchema.safeParse({ ...initial.posts[0], messageId }).success).toBe(false);
    },
  );
  it("rejects duplicates and future observation times", () => {
    expect(
      publicSnapshotSchema.safeParse({ ...initial, posts: [initial.posts[0], initial.posts[0]] }).success,
    ).toBe(false);
    expect(
      publicSnapshotSchema.safeParse({ ...initial, observedAt: new Date(Date.now() + 3600000).toISOString() })
        .success,
    ).toBe(false);
  });
  it("constructs only canonical source links", () => {
    expect(publicPostUrl(publicPostSchema.parse(initial.posts[0]))).toBe(
      "https://t.me/WalterBloomberg/36132",
    );
  });
});
