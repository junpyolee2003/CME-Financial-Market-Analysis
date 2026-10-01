import { SCORING } from "@/config/scoring";
import type { AlertRule, NewsEvent, Preferences } from "./types";
export function priority(score: number) {
  return score >= SCORING.CRITICAL
    ? "CRITICAL"
    : score >= SCORING.HIGH
      ? "HIGH PRIORITY"
      : score >= SCORING.IMPORTANT
        ? "IMPORTANT"
        : "FEED";
}
export function matchesRule(event: NewsEvent, rule: AlertRule): boolean {
  const text = event.items
    .map((i) => i.body)
    .join(" ")
    .toLowerCase();
  return (
    rule.enabled &&
    (event.alertScore ?? event.importanceScore) >= rule.minimumScore &&
    (!rule.asset || event.assets.includes(rule.asset)) &&
    (!rule.categories.length || rule.categories.some((c) => event.categories.includes(c))) &&
    (!rule.keywords.length || rule.keywords.some((k) => text.includes(k.toLowerCase())))
  );
}
export function alertChannels(event: NewsEvent, preferences: Preferences): Array<"browser" | "telegram"> {
  const result = new Set<"browser" | "telegram">();
  if ((event.alertScore ?? event.importanceScore) >= preferences.threshold) result.add("browser");
  for (const rule of preferences.rules)
    if (matchesRule(event, rule)) for (const channel of rule.channels) result.add(channel);
  return [...result];
}
