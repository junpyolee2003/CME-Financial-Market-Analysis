import { PGlite } from "@electric-sql/pglite";
import { fromTelegram } from "@/sources/telegram";
import { normalize } from "@/core/normalize";
import { analyzer } from "@/core/analyzer";
import { findDuplicate } from "@/core/dedup";
import { makeEvent } from "@/core/events";
import { alertChannels } from "@/core/alerts";
import { DEDUP } from "@/config/scoring";
import type { NewsEvent, Preferences } from "@/core/types";
const defaults: Preferences = { threshold: 80, keywords: [], rules: [] };
export class LocalStore {
  database: PGlite;
  private tail: Promise<unknown> = Promise.resolve();
  constructor(path?: string) {
    this.database = new PGlite(path);
  }
  async close() {
    await this.tail;
    await this.database.close();
  }
  async init() {
    await this.database.exec(`
      CREATE TABLE IF NOT EXISTS local_events(id TEXT PRIMARY KEY, published_at TIMESTAMPTZ NOT NULL, payload JSONB NOT NULL);
      CREATE INDEX IF NOT EXISTS local_events_time ON local_events(published_at DESC);
      CREATE TABLE IF NOT EXISTS local_receipts(id TEXT PRIMARY KEY, event_id TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS local_preferences(id INT PRIMARY KEY, payload JSONB NOT NULL);
      CREATE TABLE IF NOT EXISTS local_alerts(id TEXT PRIMARY KEY, event_id TEXT NOT NULL, channel TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', attempts INT NOT NULL DEFAULT 0, error TEXT, retry_at TIMESTAMPTZ NOT NULL DEFAULT now());
      CREATE TABLE IF NOT EXISTS local_latency(id BIGSERIAL PRIMARY KEY, payload JSONB NOT NULL);
      CREATE TABLE IF NOT EXISTS local_telegram_checkpoints(
        source_id TEXT PRIMARY KEY,
        last_processed_message_id BIGINT NOT NULL DEFAULT 0,
        last_received_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
      );
      ALTER TABLE local_telegram_checkpoints ADD COLUMN IF NOT EXISTS last_received_at TIMESTAMPTZ;
      CREATE TABLE IF NOT EXISTS local_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
      INSERT INTO local_telegram_checkpoints(source_id,last_processed_message_id)
      SELECT split_part(id,'-',1),max(split_part(id,'-',2)::bigint)
      FROM local_receipts
      WHERE id ~ '^(WalterBloomberg|FinancialJuice)-[1-9][0-9]*$'
      GROUP BY split_part(id,'-',1)
      ON CONFLICT(source_id) DO UPDATE SET
        last_processed_message_id=greatest(local_telegram_checkpoints.last_processed_message_id,excluded.last_processed_message_id),
        updated_at=now();
      UPDATE local_telegram_checkpoints checkpoint SET last_received_at=recovered.last_received_at
      FROM (
        SELECT item->>'sourceId' AS source_id,max((item->>'receivedAt')::timestamptz) AS last_received_at
        FROM local_events,jsonb_array_elements(payload->'items') item
        GROUP BY item->>'sourceId'
      ) recovered
      WHERE checkpoint.source_id=recovered.source_id AND checkpoint.last_received_at IS NULL;
    `);
    await this.migrateAnalysis("rates-bonds-v2");
  }
  private async migrateAnalysis(version: string) {
    const applied = (
      await this.database.query<{ value: string }>("SELECT value FROM local_metadata WHERE key='analysis-version'")
    ).rows[0]?.value;
    if (applied === version) return;
    const rows = (await this.database.query<{ id: string; payload: NewsEvent }>("SELECT id,payload FROM local_events"))
      .rows;
    await this.database.transaction(async (tx) => {
      for (const row of rows) {
        let event = row.payload;
        for (const item of row.payload.items)
          event = makeEvent(item, await analyzer.analyze(item), event, item.similarity);
        await tx.query("UPDATE local_events SET payload=$2 WHERE id=$1", [row.id, JSON.stringify(event)]);
      }
      await tx.query(
        "INSERT INTO local_metadata(key,value) VALUES('analysis-version',$1) ON CONFLICT(key) DO UPDATE SET value=$1",
        [version],
      );
    });
    if (rows.length)
      console.info(JSON.stringify({ type: "analysis_migration", version, eventsReclassified: rows.length }));
  }
  async checkpoints() {
    const rows = (
      await this.database.query<{
        sourceId: string;
        lastProcessedMessageId: bigint | string | number;
        lastReceivedAt: Date | string | null;
        updatedAt: Date | string;
      }>(
        'SELECT source_id AS "sourceId",last_processed_message_id AS "lastProcessedMessageId",last_received_at AS "lastReceivedAt",updated_at AS "updatedAt" FROM local_telegram_checkpoints',
      )
    ).rows;
    return Object.fromEntries(
      rows.map((row) => [
        row.sourceId,
        {
          lastProcessedMessageId: String(row.lastProcessedMessageId),
          lastReceivedAt: row.lastReceivedAt ? new Date(row.lastReceivedAt).toISOString() : null,
          updatedAt: new Date(row.updatedAt).toISOString(),
        },
      ]),
    );
  }
  async preferences() {
    return (
      (
        await this.database.query<{ payload: Preferences }>(
          "SELECT payload FROM local_preferences WHERE id=1",
        )
      ).rows[0]?.payload ?? defaults
    );
  }
  async savePreferences(value: Preferences) {
    await this.database.query(
      "INSERT INTO local_preferences VALUES(1,$1) ON CONFLICT(id) DO UPDATE SET payload=$1",
      [JSON.stringify(value)],
    );
  }
  async events(options: { q?: string; asset?: string; minimum?: number; cursor?: string } = {}) {
    const result = await this.database.query<{ payload: NewsEvent }>(
      `SELECT payload FROM local_events WHERE
      ($1::text IS NULL OR payload->'assets' ? $1) AND
      (payload->>'importanceScore')::int >= $2 AND
      ($3::text IS NULL OR EXISTS (SELECT 1 FROM jsonb_array_elements(payload->'items') i WHERE position(lower($3) in lower(i->>'body')) > 0)) AND
      ($4::timestamptz IS NULL OR published_at < $4::timestamptz)
      ORDER BY published_at DESC LIMIT 150`,
      [options.asset ?? null, options.minimum ?? 0, options.q || null, options.cursor ?? null],
    );
    return result.rows.map((r) => r.payload);
  }
  ingest(payload: unknown) {
    const work = this.tail.then(() => this.process(payload));
    this.tail = work.catch(() => {});
    return work;
  }
  private async process(payload: unknown) {
    const started = performance.now();
    const item = normalize(fromTelegram(payload));
    const normalizedAt = new Date().toISOString();
    const analysis = await analyzer.analyze(item);
    const classifiedAt = new Date().toISOString();
    let dedupeCheckedAt = classifiedAt;
    const prefs = await this.preferences();
    const result = await this.database.transaction(async (tx) => {
      const old = await tx.query<{ payload: NewsEvent }>(
        "SELECT e.payload FROM local_receipts r JOIN local_events e ON e.id=r.event_id WHERE r.id=$1",
        [item.id],
      );
      if (old.rows[0]) {
        await tx.query(
          `INSERT INTO local_telegram_checkpoints(source_id,last_processed_message_id,last_received_at) VALUES($1,$2,$3)
           ON CONFLICT(source_id) DO UPDATE SET
             last_received_at=CASE WHEN excluded.last_processed_message_id>=local_telegram_checkpoints.last_processed_message_id THEN excluded.last_received_at ELSE local_telegram_checkpoints.last_received_at END,
             last_processed_message_id=greatest(local_telegram_checkpoints.last_processed_message_id,excluded.last_processed_message_id),updated_at=now()`,
          [item.sourceId, item.externalId, item.receivedAt],
        );
        return { event: old.rows[0].payload, duplicate: true };
      }
      const rows = await tx.query<{ payload: NewsEvent }>(
        "SELECT payload FROM local_events WHERE published_at BETWEEN $1 AND $2 ORDER BY published_at DESC LIMIT $3",
        [
          new Date(Date.parse(item.publishedAt) - DEDUP.WINDOW_MS),
          new Date(Date.parse(item.publishedAt) + DEDUP.WINDOW_MS),
          DEDUP.CANDIDATE_LIMIT,
        ],
      );
      const match = findDuplicate(
        item,
        rows.rows.map((r) => r.payload),
      );
      dedupeCheckedAt = new Date().toISOString();
      const event = makeEvent(item, analysis, match?.event, match?.similarity);
      Object.assign(
        event.items.find((i) => i.id === item.id)!,
        { classifiedAt },
      );
      await tx.query("INSERT INTO local_events VALUES($1,$2,$3) ON CONFLICT(id) DO UPDATE SET payload=$3", [
        event.id,
        event.publishedAt,
        JSON.stringify(event),
      ]);
      await tx.query("INSERT INTO local_receipts VALUES($1,$2)", [item.id, event.id]);
      await tx.query(
        `INSERT INTO local_telegram_checkpoints(source_id,last_processed_message_id,last_received_at) VALUES($1,$2,$3)
         ON CONFLICT(source_id) DO UPDATE SET
           last_received_at=CASE WHEN excluded.last_processed_message_id>=local_telegram_checkpoints.last_processed_message_id THEN excluded.last_received_at ELSE local_telegram_checkpoints.last_received_at END,
           last_processed_message_id=greatest(local_telegram_checkpoints.last_processed_message_id,excluded.last_processed_message_id),updated_at=now()`,
        [item.sourceId, item.externalId, item.receivedAt],
      );
      for (const channel of alertChannels(event, prefs)) {
        await tx.query(
          "INSERT INTO local_alerts(id,event_id,channel) VALUES($1,$2,$3) ON CONFLICT(id) DO NOTHING",
          [`${event.id}-${channel}`, event.id, channel],
        );
      }
      return { event, duplicate: false };
    });
    if (!result.duplicate) {
      const storedAt = new Date().toISOString();
      Object.assign(
        result.event.items.find((i) => i.id === item.id)!,
        { storedAt },
      );
      // Local SSE polls this committed DB every 1s; pushedAt is recorded on SSE handoff.
      await this.database.query("UPDATE local_events SET payload=$2 WHERE id=$1", [
        result.event.id,
        JSON.stringify(result.event),
      ]);
      await this.database.query("INSERT INTO local_latency(payload) VALUES($1)", [
        JSON.stringify({
          at: storedAt,
          totalMs: Math.round(performance.now() - started),
          receivedToPushMs: null,
        }),
      ]);
      await this.database.exec(
        "DELETE FROM local_latency WHERE id NOT IN (SELECT id FROM local_latency ORDER BY id DESC LIMIT 200)",
      );
      console.info(
        JSON.stringify({
          type: "pipeline_trace",
          source: item.source,
          sourceId: item.sourceId,
          telegramMessageId: item.externalId,
          headline: item.headline,
          stages: {
            TELEGRAM_RECEIVED: item.receivedAt,
            NORMALIZED: normalizedAt,
            CLASSIFIED: classifiedAt,
            SCORED: {
              at: classifiedAt,
              macroImportance: analysis.macroImportance,
              assetRelevance: analysis.assetRelevance,
              breaking: analysis.breaking,
              alertScore: analysis.alertScore,
            },
            DEDUPE_CHECKED: dedupeCheckedAt,
            DB_STORED: storedAt,
          },
          eventId: result.event.id,
        }),
      );
    }
    return result.event;
  }
  async pushed(ids: string[]) {
    const at = new Date().toISOString();
    for (const id of ids) {
      const before = (
        await this.database.query<{ payload: NewsEvent }>("SELECT payload FROM local_events WHERE id=$1", [id])
      ).rows[0]?.payload;
      // Atomic JSON update avoids overwriting an event concurrently merged by ingestion.
      await this.database.query(
        `UPDATE local_events SET payload=jsonb_set(payload, '{items}',
        (SELECT jsonb_agg(CASE WHEN i->>'pushedAt' IS NULL THEN i || jsonb_build_object('pushedAt',$2::text) ELSE i END) FROM jsonb_array_elements(payload->'items') i)) WHERE id=$1`,
        [id, at],
      );
      await this.database.query(
        "UPDATE local_alerts SET status='sent' WHERE event_id=$1 AND channel='browser' AND status='pending'",
        [id],
      );
      if (process.env.NODE_ENV !== "production" && before)
        for (const item of before.items.filter((entry) => !entry.pushedAt))
          console.info(
            JSON.stringify({
              type: "pipeline_trace",
              sourceId: item.sourceId,
              telegramMessageId: item.externalId,
              eventId: id,
              stages: { SSE_PUSHED: at },
            }),
          );
    }
  }
  async analytics() {
    const events = await this.events();
    const notifications = (
      await this.database.query(
        'SELECT id,event_id AS "eventId",channel,status,attempts,error FROM local_alerts ORDER BY retry_at DESC LIMIT 30',
      )
    ).rows;
    const elapsed = events
      .flatMap((e) =>
        e.items.filter((i) => i.pushedAt).map((i) => Date.parse(i.pushedAt!) - Date.parse(i.receivedAt)),
      )
      .sort((a, b) => a - b);
    return {
      sampleEvents: events.length,
      rawHeadlines: events.reduce((n, e) => n + e.items.length, 0),
      confirmed: events.filter((e) => (e.sourceCount ?? 1) > 1).length,
      critical: events.filter((e) => e.importanceScore >= 90).length,
      notifications,
      p95ReceivedToPushMs: elapsed.length ? elapsed[Math.ceil(elapsed.length * 0.95) - 1] : null,
    };
  }
  async dispatchTelegram() {
    const rows = (
      await this.database.query<{ id: string; payload: NewsEvent; attempts: number }>(
        "SELECT a.id,a.attempts,e.payload FROM local_alerts a JOIN local_events e ON e.id=a.event_id WHERE a.channel='telegram' AND a.status='pending' AND a.retry_at <= now() LIMIT 10",
      )
    ).rows;
    for (const row of rows) {
      try {
        const token = process.env.TELEGRAM_ALERT_BOT_TOKEN,
          chat = process.env.TELEGRAM_ALERT_CHAT_ID;
        if (!token || !chat) throw new Error("Telegram alert credentials missing");
        const response = await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            chat_id: chat,
            text: `${row.payload.importanceScore}/100 ${row.payload.headline}\n${row.payload.items.map((i) => i.sourceUrl).join("\n")}`,
          }),
          signal: AbortSignal.timeout(10000),
        });
        const data = (await response.json()) as { ok: boolean; parameters?: { retry_after?: number } };
        if (!response.ok || !data.ok) {
          await this.database.query(
            "UPDATE local_alerts SET retry_at=now()+($2::int * interval '1 second') WHERE id=$1",
            [row.id, data.parameters?.retry_after ?? 30],
          );
          throw new Error("Telegram rejected delivery");
        }
        await this.database.query("UPDATE local_alerts SET status='sent',attempts=attempts+1 WHERE id=$1", [
          row.id,
        ]);
      } catch {
        await this.database.query(
          "UPDATE local_alerts SET attempts=attempts+1, status=CASE WHEN attempts>=4 THEN 'failed' ELSE 'pending' END, error='Delivery failed; check alert configuration',retry_at=greatest(retry_at,now()+interval '30 seconds') WHERE id=$1",
          [row.id],
        );
      }
    }
  }
}
