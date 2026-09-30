"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowLeft, RefreshCw, TerminalSquare } from "lucide-react";
import type { NewsEvent } from "@/core/types";
type Analytics = {
  sampleEvents: number;
  rawHeadlines: number;
  confirmed: number;
  critical: number;
  p95ReceivedToPushMs: number | null;
  notifications: {
    id: string;
    eventId: string;
    channel: string;
    status: string;
    attempts: number;
    error: string | null;
  }[];
};
export default function NewsDebug() {
  const [events, setEvents] = useState<NewsEvent[]>([]),
    [selected, setSelected] = useState("");
  const [analytics, setAnalytics] = useState<Analytics | null>(null),
    [error, setError] = useState("");
  async function load() {
    try {
      const [news, stats] = await Promise.all([fetch("/api/events"), fetch("/api/analytics")]);
      if (!news.ok || !stats.ok)
        throw new Error(
          news.status === 401 ? "터미널 홈에서 로그인하세요." : "DB / Redis 연결을 확인하세요.",
        );
      const payload = await news.json();
      setEvents(payload.events);
      setAnalytics(await stats.json());
      setSelected(
        (s) => s || new URLSearchParams(window.location.search).get("event") || payload.events[0]?.id || "",
      );
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to load diagnostics");
    }
  }
  useEffect(() => {
    void load();
  }, []);
  const event = events.find((e) => e.id === selected);
  return (
    <main className="debug-page">
      <header>
        <Link href="/" className="button subtle">
          <ArrowLeft size={15} />
          TERMINAL
        </Link>
        <button className="button subtle" onClick={load}>
          <RefreshCw size={14} />
          REFRESH
        </button>
      </header>
      <div className="eyebrow">
        <TerminalSquare size={14} />
        RULE ENGINE V1
      </div>
      <h1>Inside the signal.</h1>
      <p className="muted">중요도 계산, 원본 병합, 알림 처리 내역을 확인합니다.</p>
      {error && (
        <p className="error-banner" role="alert">
          {error}
        </p>
      )}
      {analytics && (
        <div className="stats-grid">
          <div className="stat-card">
            <span className="micro-label">EVENTS / RAW HEADLINES</span>
            <div className="stat-value">
              {analytics.sampleEvents}
              <small> / {analytics.rawHeadlines}</small>
            </div>
          </div>
          <div className="stat-card">
            <span className="micro-label">MERGED HEADLINES</span>
            <div className="stat-value">{analytics.rawHeadlines - analytics.sampleEvents}</div>
          </div>
          <div className="stat-card">
            <span className="micro-label">TWO-SOURCE EVENTS</span>
            <div className="stat-value">{analytics.confirmed}</div>
          </div>
          <div className="stat-card">
            <span className="micro-label">P95 RECEIVED → PUSH</span>
            <div className="stat-value">
              {analytics.p95ReceivedToPushMs ?? "—"}
              <small> ms</small>
            </div>
          </div>
        </div>
      )}
      <p className="tiny muted">
        Event analytics: latest 150 events. Latency: latest 200 worker samples; demo does not fabricate
        latency.
      </p>
      <label className="debug-select">
        Inspect event
        <select value={selected} onChange={(e) => setSelected(e.target.value)}>
          {events.map((e) => (
            <option key={e.id} value={e.id}>
              {e.importanceScore} · {e.headline}
            </option>
          ))}
        </select>
      </label>
      {event && (
        <>
          <section className="debug-card">
            <span className="micro-label">{event.id}</span>
            <h2>{event.headline}</h2>
            <div className="debug-columns">
              <div>
                <h3>IMPORTANCE · {event.importanceScore}/100</h3>
                <table>
                  <thead>
                    <tr>
                      <th>Component</th>
                      <th>Evidence</th>
                      <th>Points</th>
                    </tr>
                  </thead>
                  <tbody>
                    {event.breakdown.map((b, i) => (
                      <tr key={i}>
                        <td>{b.label}</td>
                        <td>{b.evidence}</td>
                        <td className="mono">
                          {b.points >= 0 ? "+" : ""}
                          {b.points}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot>
                    <tr>
                      <td colSpan={2}>TOTAL</td>
                      <td>{event.breakdown.reduce((sum, b) => sum + b.points, 0)}</td>
                    </tr>
                  </tfoot>
                </table>
              </div>
              <div>
                <h3>CONFIDENCE · {event.confidence}/100</h3>
                <p>Source prior + configurable reliability weight + distinct-source agreement bonus.</p>
                <div className="confidence-meter">
                  <span style={{ width: `${event.confidence}%` }} />
                </div>
                <p className="tiny muted">
                  동일 채널의 반복 보도는 신뢰도를 높이지 않습니다. 중요도와 신뢰도는 별도로 계산합니다.
                </p>
                <p className="tiny muted">
                  원본별 신뢰도: {event.items.map((i) => `${i.source} ${i.confidence}`).join(" · ")}
                </p>
                <h3>CLASSIFICATION</h3>
                <p>{event.eventType}</p>
                <div className="news-assets">
                  {event.categories.map((c) => (
                    <span key={c}>{c}</span>
                  ))}
                </div>
                <p>{event.transmission}</p>
              </div>
            </div>
          </section>
          <section className="debug-card">
            <h3>PIPELINE TIMESTAMPS (UTC)</h3>
            <p className="tiny muted">
              pushedAt = server Redis publication, not browser receipt. Target: 1?3 seconds; historical
              recovery may take longer.
            </p>
            <table>
              <thead>
                <tr>
                  <th>Source / ID</th>
                  <th>receivedAt</th>
                  <th>classifiedAt</th>
                  <th>storedAt</th>
                  <th>pushedAt</th>
                </tr>
              </thead>
              <tbody>
                {event.items.map((i) => (
                  <tr key={i.id}>
                    <td>
                      {i.source} / {i.externalId}
                    </td>
                    <td>{i.receivedAt}</td>
                    <td>{i.classifiedAt ?? "?"}</td>
                    <td>{i.storedAt ?? "?"}</td>
                    <td>{i.pushedAt ?? "?"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <h3>DUPLICATE DETECTION / ORIGINALS</h3>
            <p className="tiny muted">
              Canonical token Dice similarity ≥ 0.70 · 45-minute anchor window · numeric / polarity guards
            </p>
            <table>
              <thead>
                <tr>
                  <th>Source</th>
                  <th>Original headline</th>
                  <th>Similarity</th>
                  <th>Merged</th>
                </tr>
              </thead>
              <tbody>
                {event.items.map((i, index) => (
                  <tr key={i.id}>
                    <td>
                      <a href={i.sourceUrl} target="_blank" rel="noreferrer">
                        {i.source}
                      </a>
                    </td>
                    <td>{i.headline}</td>
                    <td>{i.similarity.toFixed(2)}</td>
                    <td>{index ? "TRUE" : "ANCHOR"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      )}
      {analytics && (
        <section className="debug-card">
          <h3>NOTIFICATION OUTBOX</h3>
          {analytics.notifications.length ? (
            <table>
              <thead>
                <tr>
                  <th>Event</th>
                  <th>Channel</th>
                  <th>Status</th>
                  <th>Attempts</th>
                  <th>Last error</th>
                </tr>
              </thead>
              <tbody>
                {analytics.notifications.map((n) => (
                  <tr key={n.id}>
                    <td>{n.eventId}</td>
                    <td>{n.channel}</td>
                    <td>{n.status}</td>
                    <td>{n.attempts}</td>
                    <td>{n.error ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="muted">No persisted delivery attempts. Demo alerts run in the browser only.</p>
          )}
        </section>
      )}
    </main>
  );
}
