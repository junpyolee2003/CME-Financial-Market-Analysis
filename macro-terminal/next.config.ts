import type { NextConfig } from "next";
const config: NextConfig = {
  distDir: process.env.PROCESSING_BACKEND === "local" ? ".next-local" : ".next",
  serverExternalPackages: ["bullmq", "ioredis", "pg"],
};
export default config;
