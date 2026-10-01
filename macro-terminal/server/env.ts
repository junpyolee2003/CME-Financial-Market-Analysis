export function newsSource(): "mock" | "telegram" {
  const value = process.env.NEWS_SOURCE ?? "telegram";
  if (value !== "mock" && value !== "telegram") throw new Error("NEWS_SOURCE must be mock or telegram");
  if (value === "mock" && process.env.NODE_ENV === "production")
    throw new Error("Synthetic news is disabled in production; use NEWS_SOURCE=telegram");
  return value;
}
export const isDemo = () => newsSource() === "mock";
export function requireEnv(key: string): string {
  const value = process.env[key];
  if (!value) throw new Error(`Missing environment variable: ${key}`);
  return value;
}

export const isPostgres = () => process.env.PROCESSING_BACKEND === "postgres";
