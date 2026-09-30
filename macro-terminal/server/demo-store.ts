import { demoNews, DEFAULT_PREFERENCES, DEMO_HEADLINES } from "@/core/demo";
import { normalize } from "@/core/normalize";
import { RuleBasedAnalyzer } from "@/core/analyzer";
import { findDuplicate } from "@/core/dedup";
import { makeEvent } from "@/core/events";
import type { NewsEvent, Preferences, RawNews } from "@/core/types";
const globals = globalThis as unknown as { macroDemo?: DemoStore };
class DemoStore {
  events: NewsEvent[] = [];
  preferences: Preferences = structuredClone(DEFAULT_PREFERENCES);
  counter = 0;
  constructor() {
    for (const raw of demoNews()) this.ingest(raw);
  }
  ingest(raw: RawNews): NewsEvent {
    const item = normalize(raw);
    const seen = this.events.find((e) => e.items.some((i) => i.id === item.id));
    if (seen) return seen;
    const duplicate = findDuplicate(item, this.events);
    const event = makeEvent(
      item,
      new RuleBasedAnalyzer().analyze(item),
      duplicate?.event,
      duplicate?.similarity,
    );
    this.events = [event, ...this.events.filter((e) => e.id !== event.id)]
      .sort((a, b) => b.publishedAt.localeCompare(a.publishedAt))
      .slice(0, 500);
    return event;
  }
  generate(): NewsEvent {
    const index = this.counter++ % DEMO_HEADLINES.length;
    const [sourceId, text] = DEMO_HEADLINES[index];
    return this.ingest({
      externalId: `mock-${Date.now()}-${this.counter}`,
      sourceId,
      text,
      publishedAt: new Date().toISOString(),
    });
  }
}
export const demoStore = () => (globals.macroDemo ??= new DemoStore());
