CREATE TABLE "TelegramInbox" (
 "id" TEXT PRIMARY KEY, "sourceId" TEXT NOT NULL, "messageId" BIGINT NOT NULL, "payload" JSONB NOT NULL,
 "status" TEXT NOT NULL DEFAULT 'pending', "attempts" INTEGER NOT NULL DEFAULT 0,
 "availableAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
 "lockedUntil" TIMESTAMP(3), "leaseOwner" TEXT, "error" TEXT,
 "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CONSTRAINT "TelegramInbox_sourceId_messageId_key" UNIQUE ("sourceId", "messageId")
);
CREATE INDEX "TelegramInbox_status_availableAt_idx" ON "TelegramInbox"("status","availableAt");
CREATE TABLE "TelegramCheckpoint" (
 "sourceId" TEXT PRIMARY KEY, "lastProcessedMessageId" BIGINT NOT NULL DEFAULT 0,
 "lastEnqueuedMessageId" BIGINT NOT NULL DEFAULT 0, "updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE "WorkerHealth" ("name" TEXT PRIMARY KEY, "payload" JSONB NOT NULL,"updatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE "LoginBucket" ("key" TEXT PRIMARY KEY, "count" INTEGER NOT NULL DEFAULT 0, "expiresAt" TIMESTAMP(3) NOT NULL);
ALTER TABLE "NotificationLog" ADD COLUMN "retryAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
 ADD COLUMN "lockedUntil" TIMESTAMP(3), ADD COLUMN "leaseOwner" TEXT;
