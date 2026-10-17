/*
 * Work4 Gold local news export — USER-INITIATED, SAME-ORIGIN, READ-ONLY.
 *
 * Run in the authenticated Gold macro-terminal browser page DevTools console,
 * only after reviewing this source and explicitly authorizing a local export.
 * No Telegram login, bot polling, server mutations, tokens, off-origin calls,
 * article bodies in the exported file, or automatic trading.
 *
 * Deliberately exports ONLY THE FIRST 150 EVENTS. Gold /api/events pagination
 * uses publishedAt < cursor and can skip boundary timestamp ties. Completeness
 * and acquisition/revision histories are NOT attested by a page snapshot.
 */
(async function exportGoldLocalLatestEvents() {
  "use strict";
  const UPSTREAM = "63db5c540d0aab64505fc61ce447ce2143c4380a";
  const endpoint = new URL("/api/events?minimum=0", location.origin);
  if (!["http:", "https:"].includes(location.protocol)) throw Error("GOLD_HTTPS_OR_LOCAL_HTTP_REQUIRED");
  if (location.protocol !== "https:" && !["localhost", "127.0.0.1"].includes(location.hostname))
    throw Error("GOLD_SECURE_OR_LOCAL_ORIGIN_REQUIRED");
  // Reject the Gold app's mock/demo store even when it returns realistic events.
  // An offline live receiver may still have genuine archived data: keep health
  // status separate from archival source authenticity and first receipt.
  const healthRes = await fetch(new URL("/api/health/telegram", location.origin).toString(), {
    method:"GET", credentials:"same-origin", cache:"no-store",
    headers:{Accept:"application/json"}
  });
  if (!healthRes.ok) throw Error("GOLD_SOURCE_MODE_HEALTH_UNAVAILABLE");
  const health = await healthRes.json();
  if (!health || typeof health !== "object" || typeof health.reason !== "string")
    throw Error("GOLD_SOURCE_MODE_NOT_VERIFIABLE");
  if (health.reason.includes("NEWS_SOURCE=mock"))
    throw Error("GOLD_MOCK_NEWS_MUST_NOT_BE_EXPORTED_AS_REAL");
  const res = await fetch(endpoint.toString(), {
    method: "GET", credentials: "same-origin", cache: "no-store",
    headers: { Accept: "application/json" }
  });
  if (!res.ok) throw Error("GOLD_AUTHENTICATED_EVENTS_READ_FAILED_" + res.status);
  const payload = await res.json();
  if (!payload || !Array.isArray(payload.events) || payload.events.length > 150)
    throw Error("GOLD_BOUNDED_EVENTS_RESPONSE_REQUIRED");
  const sourceNames = new Set(["WalterBloomberg", "FinancialJuice"]);
  const allowedAssets = new Set(["NASDAQ","GOLD","SILVER","WTI","NATGAS","DXY","UST2Y","UST10Y",
                                  "SP500","BRENT","COPPER","COMMODITIES"]);
  const timestamp = new Date().toISOString();
  const bytes = new TextEncoder();
  async function sha256(input) {
    const data = await crypto.subtle.digest("SHA-256", bytes.encode(input));
    return Array.from(new Uint8Array(data), n => n.toString(16).padStart(2, "0")).join("");
  }
  const records = [], seen = new Map();
  for (const e of payload.events) {
    if (!e || typeof e.id !== "string" || !Array.isArray(e.items))
      throw Error("GOLD_EVENT_SCHEMA_REQUIRED");
    for (const x of e.items) {
      if (!x || !sourceNames.has(x.sourceId) || !/^[1-9]\d*$/.test(String(x.externalId)) ||
          x.id !== x.sourceId + "-" + x.externalId ||
          x.sourceUrl !== "https://t.me/" + x.sourceId + "/" + x.externalId ||
          x.duplicateGroupId !== e.id ||
          typeof x.body !== "string" || !x.body.trim() ||
          !Array.isArray(x.assets) || !x.assets.every(v => allowedAssets.has(v)) ||
          !Array.isArray(x.categories) || !Array.isArray(x.direction) ||
          typeof x.headline !== "string" ||
          typeof x.publishedAt !== "string" || typeof x.receivedAt !== "string")
        throw Error("GOLD_NEWS_ITEM_SOURCE_OR_SCHEMA_MISMATCH");
      const record = {
        exportVersion:"gold.NewsItem.v1", upstreamCommit:UPSTREAM,
        id:x.id, sourceId:x.sourceId, externalId:String(x.externalId), sourceUrl:x.sourceUrl,
        headline:x.headline, bodyHash:await sha256(x.body),
        publishedAt:x.publishedAt, receivedAt:x.receivedAt,
        classifiedAt:x.classifiedAt ?? null, storedAt:x.storedAt ?? null, pushedAt:x.pushedAt ?? null,
        importanceScore:x.importanceScore ?? null, confidence:x.confidence ?? null,
        sourceReliability:x.sourceReliability ?? null,
        assets:x.assets, categories:x.categories, countries:x.countries ?? [],
        direction:x.direction, eventType:x.eventType, duplicateGroupId:x.duplicateGroupId,
        telegramVerified:x.telegramVerified === true ? true : null,
        originMode:"UNKNOWN", revision:0, revisionHistory:"UNKNOWN_REVISION_HISTORY",
        exportedAt:timestamp
      };
      const identity = x.sourceId + ":" + x.externalId;
      const serialized = JSON.stringify(record);
      if (seen.has(identity)) {
        if (seen.get(identity) !== serialized) throw Error("GOLD_EDIT_OR_CLUSTER_CONFLICT_NOT_EXPORTED");
        continue;
      }
      seen.set(identity, serialized);
      records.push(record);
    }
  }
  records.sort((a,b) =>
    a.receivedAt.localeCompare(b.receivedAt) || a.sourceId.localeCompare(b.sourceId) ||
    a.externalId.localeCompare(b.externalId));
  if (!records.length) {
    console.info("Gold export: 0 events. No live-news claim and no file created.");
    return;
  }
  const jsonl = records.map(x => JSON.stringify(x)).join("\n") + "\n";
  if (bytes.encode(jsonl).byteLength > 16 * 1024 * 1024)
    throw Error("GOLD_EXPORT_TOO_LARGE");
  const url = URL.createObjectURL(new Blob([jsonl], {type:"application/x-ndjson"}));
  try {
    const link = document.createElement("a");
    link.href = url;
    link.download = "gold_news_metadata_" + timestamp.replace(/[:.]/g,"-") + ".jsonl";
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    // Browsers may defer completion of the download after this event loop turn.
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
  console.info(JSON.stringify({
    status:"LOCAL_GOLD_PAGE_METADATA_EXPORTED_NOT_PIT_ATTESTED",
    events:payload.events.length, rows:records.length,
    gold_health_connected:health.connected === true,
    possibly_more_pages:payload.events.length === 150,
    whole_history_verified:false, first_live_receipt_verified:false,
    article_body_exported:false, credential_exported:false,
    account_requests:0, external_orders:0, execution_permitted:false
  }));
})();
