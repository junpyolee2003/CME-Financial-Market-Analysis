ALTER TABLE "NewsItem" ADD COLUMN "classifiedAt" TIMESTAMP(3), ADD COLUMN "storedAt" TIMESTAMP(3), ADD COLUMN "pushedAt" TIMESTAMP(3), ADD COLUMN "telegramVerified" BOOLEAN NOT NULL DEFAULT false;
CREATE INDEX "NewsItem_telegramVerified_idx" ON "NewsItem"("telegramVerified");
