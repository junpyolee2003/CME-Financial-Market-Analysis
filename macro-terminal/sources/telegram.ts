import { z } from "zod";
import { normalize } from "@/core/normalize";
import { SOURCES } from "@/config/sources";
import type { NewsSource, RawNews, SourceId } from "@/core/types";
export const telegramEnvelope = z
  .object({
    telegramMessageId: z.number().int().positive(),
    channelName: z.enum(["WalterBloomberg", "FinancialJuice"]),
    text: z.string().trim().min(1).max(16000),
    publishedAt: z.iso.datetime(),
    receivedAt: z.iso.datetime(),
    messageUrl: z.string().url(),
  })
  .refine(
    (v) => v.messageUrl === `https://t.me/${v.channelName}/${v.telegramMessageId}`,
    "Message URL mismatch",
  );
export function fromTelegram(value: unknown): RawNews {
  const v = telegramEnvelope.parse(value);
  return {
    externalId: String(v.telegramMessageId),
    sourceId: v.channelName,
    text: v.text,
    publishedAt: v.publishedAt,
    receivedAt: v.receivedAt,
  };
}
class TelegramSource implements NewsSource {
  constructor(
    readonly id: SourceId,
    private readonly receive: () => Promise<RawNews[]>,
  ) {}
  get sourceName() {
    return SOURCES[this.id].name;
  }
  get sourceReliability() {
    return SOURCES[this.id].reliability;
  }
  async fetchNews() {
    return (await this.receive()).filter((v) => v.sourceId === this.id);
  }
  normalize(raw: RawNews) {
    if (raw.sourceId !== this.id) throw new Error("Source mismatch");
    return normalize(raw);
  }
}
export class WalterBloombergSource extends TelegramSource {
  constructor(receive: () => Promise<RawNews[]>) {
    super("WalterBloomberg", receive);
  }
}
export class FinancialJuiceSource extends TelegramSource {
  constructor(receive: () => Promise<RawNews[]>) {
    super("FinancialJuice", receive);
  }
}
