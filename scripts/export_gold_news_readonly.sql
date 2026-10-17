\\set ON_ERROR_STOP on
-- Run only against an explicitly authorized gold PostgreSQL archive.
-- Example: psql --no-psqlrc --quiet --tuples-only --no-align --file scripts/export_gold_news_readonly.sql > gold-news.jsonl
-- Credentials stay in the user's existing local configuration. No alert queries.
BEGIN TRANSACTION READ ONLY;
SELECT json_build_object(
  'exportVersion','gold.NewsItem.v1',
  'upstreamCommit','63db5c540d0aab64505fc61ce447ce2143c4380a',
  'sourceId',i."sourceId",'externalId',i."externalId",'sourceUrl',i."sourceUrl",
  'bodyHash',encode(sha256(convert_to(i.body,'UTF8')),'hex'),'headline',i.headline,
  'publishedAt',i."publishedAt",'receivedAt',i."receivedAt",'classifiedAt',i."classifiedAt",
  'storedAt',i."storedAt",'pushedAt',i."pushedAt",'importanceScore',i."importanceScore",
  'confidence',i.confidence,'sourceReliability',s.reliability,'assets',i.assets,
  'categories',i.categories,'countries',i.countries,'direction',i.direction,
  'eventType',i."eventType",'duplicateGroupId',i."duplicateGroupId",
  'telegramVerified',i."telegramVerified",'originMode','UNKNOWN',
  'revisionHistory','UNKNOWN_REVISION_HISTORY','exportedAt',transaction_timestamp()
 )::text
 FROM "NewsItem" i JOIN "NewsSource" s ON s.id=i."sourceId"
 WHERE i."telegramVerified" IS TRUE
 ORDER BY i."publishedAt",i."sourceId",i."externalId"
;
ROLLBACK;
