-- CreateSchema
CREATE SCHEMA IF NOT EXISTS "public";

-- CreateTable
CREATE TABLE "NewsSource" (
    "id" TEXT NOT NULL,
    "sourceName" TEXT NOT NULL,
    "reliability" INTEGER NOT NULL,
    "sourceUrl" TEXT NOT NULL,

    CONSTRAINT "NewsSource_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "NewsItem" (
    "id" TEXT NOT NULL,
    "externalId" TEXT NOT NULL,
    "headline" TEXT NOT NULL,
    "body" TEXT NOT NULL,
    "sourceId" TEXT NOT NULL,
    "sourceUrl" TEXT NOT NULL,
    "publishedAt" TIMESTAMP(3) NOT NULL,
    "receivedAt" TIMESTAMP(3) NOT NULL,
    "assets" TEXT[],
    "categories" TEXT[],
    "countries" TEXT[],
    "importanceScore" INTEGER NOT NULL,
    "sentiment" TEXT NOT NULL,
    "direction" JSONB NOT NULL,
    "eventType" TEXT NOT NULL,
    "isBreaking" BOOLEAN NOT NULL,
    "confidence" INTEGER NOT NULL,
    "duplicateGroupId" TEXT NOT NULL,
    "similarity" DOUBLE PRECISION NOT NULL DEFAULT 1,
    "analysis" JSONB NOT NULL,

    CONSTRAINT "NewsItem_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "NewsEvent" (
    "id" TEXT NOT NULL,
    "headline" TEXT NOT NULL,
    "publishedAt" TIMESTAMP(3) NOT NULL,
    "updatedAt" TIMESTAMP(3) NOT NULL,
    "importanceScore" INTEGER NOT NULL,
    "confidence" INTEGER NOT NULL,
    "isBreaking" BOOLEAN NOT NULL,
    "assets" TEXT[],
    "categories" TEXT[],
    "analysis" JSONB NOT NULL,

    CONSTRAINT "NewsEvent_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Asset" (
    "symbol" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "drivers" TEXT[],

    CONSTRAINT "Asset_pkey" PRIMARY KEY ("symbol")
);

-- CreateTable
CREATE TABLE "Category" (
    "code" TEXT NOT NULL,
    "name" TEXT NOT NULL,

    CONSTRAINT "Category_pkey" PRIMARY KEY ("code")
);

-- CreateTable
CREATE TABLE "AlertRule" (
    "id" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "asset" TEXT,
    "minimumScore" INTEGER NOT NULL DEFAULT 80,
    "categories" TEXT[],
    "keywords" TEXT[],
    "channels" TEXT[],
    "enabled" BOOLEAN NOT NULL DEFAULT true,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "AlertRule_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "UserKeyword" (
    "id" TEXT NOT NULL,
    "keyword" TEXT NOT NULL,

    CONSTRAINT "UserKeyword_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "NotificationLog" (
    "id" TEXT NOT NULL,
    "eventId" TEXT NOT NULL,
    "channel" TEXT NOT NULL,
    "status" TEXT NOT NULL DEFAULT 'pending',
    "attempts" INTEGER NOT NULL DEFAULT 0,
    "error" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "sentAt" TIMESTAMP(3),

    CONSTRAINT "NotificationLog_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "MarketData" (
    "symbol" TEXT NOT NULL,
    "value" DOUBLE PRECISION NOT NULL,
    "change" DOUBLE PRECISION NOT NULL,
    "unit" TEXT NOT NULL,
    "provider" TEXT NOT NULL,
    "isMock" BOOLEAN NOT NULL DEFAULT true,
    "observedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "MarketData_pkey" PRIMARY KEY ("symbol")
);

-- CreateTable
CREATE TABLE "Setting" (
    "key" TEXT NOT NULL,
    "value" JSONB NOT NULL,

    CONSTRAINT "Setting_pkey" PRIMARY KEY ("key")
);

-- CreateIndex
CREATE UNIQUE INDEX "NewsSource_sourceName_key" ON "NewsSource"("sourceName");

-- CreateIndex
CREATE INDEX "NewsItem_publishedAt_idx" ON "NewsItem"("publishedAt");

-- CreateIndex
CREATE INDEX "NewsItem_duplicateGroupId_idx" ON "NewsItem"("duplicateGroupId");

-- CreateIndex
CREATE UNIQUE INDEX "NewsItem_sourceId_externalId_key" ON "NewsItem"("sourceId", "externalId");

-- CreateIndex
CREATE INDEX "NewsEvent_publishedAt_idx" ON "NewsEvent"("publishedAt" DESC);

-- CreateIndex
CREATE INDEX "NewsEvent_importanceScore_idx" ON "NewsEvent"("importanceScore");

-- CreateIndex
CREATE INDEX "NewsEvent_assets_idx" ON "NewsEvent" USING GIN ("assets");

-- CreateIndex
CREATE INDEX "NewsEvent_categories_idx" ON "NewsEvent" USING GIN ("categories");

-- CreateIndex
CREATE UNIQUE INDEX "UserKeyword_keyword_key" ON "UserKeyword"("keyword");

-- CreateIndex
CREATE INDEX "NotificationLog_status_createdAt_idx" ON "NotificationLog"("status", "createdAt");

-- CreateIndex
CREATE UNIQUE INDEX "NotificationLog_eventId_channel_key" ON "NotificationLog"("eventId", "channel");

-- AddForeignKey
ALTER TABLE "NewsItem" ADD CONSTRAINT "NewsItem_sourceId_fkey" FOREIGN KEY ("sourceId") REFERENCES "NewsSource"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "NewsItem" ADD CONSTRAINT "NewsItem_duplicateGroupId_fkey" FOREIGN KEY ("duplicateGroupId") REFERENCES "NewsEvent"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "NotificationLog" ADD CONSTRAINT "NotificationLog_eventId_fkey" FOREIGN KEY ("eventId") REFERENCES "NewsEvent"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
