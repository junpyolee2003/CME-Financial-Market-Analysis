// SQL is shared with the PostgreSQL migration/recovery integration tests.
export const CLAIM_INBOX = `
WITH candidate AS (
 SELECT q.id FROM "TelegramInbox" q
 WHERE q.status <> 'done' AND q."availableAt" <= now()
 AND (q.status = 'pending' OR q."lockedUntil" < now())
 AND NOT EXISTS (SELECT 1 FROM "TelegramInbox" earlier WHERE earlier."sourceId"=q."sourceId" AND earlier."messageId" < q."messageId" AND earlier.status <> 'done')
 ORDER BY q."createdAt", q."messageId" FOR UPDATE OF q SKIP LOCKED LIMIT 1
)
UPDATE "TelegramInbox" q SET status='processing', "leaseOwner"=$1,
 "lockedUntil"=now()+interval '60 seconds', attempts=attempts+1
FROM candidate c WHERE q.id=c.id RETURNING q.*`;
export const ADVANCE_CHECKPOINT = `INSERT INTO "TelegramCheckpoint" ("sourceId","lastProcessedMessageId") VALUES ($1,$2)
ON CONFLICT ("sourceId") DO UPDATE SET "lastProcessedMessageId"=GREATEST("TelegramCheckpoint"."lastProcessedMessageId", EXCLUDED."lastProcessedMessageId"),"updatedAt"=now()`;
export const LOGIN_RATE_LIMIT = `INSERT INTO "LoginBucket" (key,count,"expiresAt") VALUES ('terminal',1,now()+interval '60 seconds')
ON CONFLICT (key) DO UPDATE SET count=CASE WHEN "LoginBucket"."expiresAt"<=now() THEN 1 ELSE "LoginBucket".count+1 END,
"expiresAt"=CASE WHEN "LoginBucket"."expiresAt"<=now() THEN now()+interval '60 seconds' ELSE "LoginBucket"."expiresAt" END RETURNING count`;
