import "dotenv/config";
import { isDemo } from "@/server/env";
if (!isDemo())
  throw new Error("Mock generator requires NEWS_SOURCE=mock in development. Never queues production news.");
console.info(
  "Open the dashboard and click GENERATE DEMO EVENT. Samples stay in memory; no database/Redis writes.",
);
