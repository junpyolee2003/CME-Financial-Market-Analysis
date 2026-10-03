// Display-only density settings. They never modify technical evidence or models.
export const OVERLAY_STORAGE_KEY = "cme.chart.overlays.v1";
export const DEFAULT_OVERLAYS = {
  master: true,
  support: true,
  trend: true,
  fibonacci: false,
  events: false,
  volume: true,
  labels: false,
  density: "major",
};
export type OverlayPreferences = typeof DEFAULT_OVERLAYS;
export function parseOverlayPreferences(
  raw: string | null,
): OverlayPreferences {
  try {
    const value = JSON.parse(raw ?? "{}");
    const next = { ...DEFAULT_OVERLAYS };
    for (const key of [
      "master",
      "support",
      "trend",
      "fibonacci",
      "events",
      "volume",
      "labels",
    ] as const)
      if (typeof value?.[key] === "boolean") next[key] = value[key];
    if (["major", "near", "all"].includes(value?.density))
      next.density = value.density;
    return next;
  } catch {
    return { ...DEFAULT_OVERLAYS };
  }
}
export function selectAutomaticLevels<T extends { price: number }>(
  rows: T[],
  reference: number | undefined,
  density: string,
): T[] {
  const valid = rows.filter((r) => Number.isFinite(r.price));
  if (!Number.isFinite(reference) || reference === undefined)
    return density === "all" ? valid : valid.slice(0, 4);
  const sorted = [...valid].sort(
    (a, b) => Math.abs(a.price - reference) - Math.abs(b.price - reference),
  );
  return density === "all"
    ? sorted
    : density === "near"
      ? sorted.filter(
          (r) =>
            Math.abs(r.price - reference) <=
            Math.max(Math.abs(reference) * 0.03, 1e-9),
        )
      : sorted.slice(0, 4);
}
