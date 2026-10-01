import { PrismaPg } from "@prisma/adapter-pg";
import { PrismaClient } from "@/generated/prisma/client";
const globalDb = globalThis as unknown as { prisma?: PrismaClient };
export function db(): PrismaClient {
  if (!globalDb.prisma) {
    if (!process.env.DATABASE_URL) throw new Error("DATABASE_URL required for live mode");
    globalDb.prisma = new PrismaClient({
      adapter: new PrismaPg({
        connectionString: process.env.DATABASE_URL,
        connectionTimeoutMillis: 5000,
        max: 5,
      }),
    });
  }
  return globalDb.prisma;
}
