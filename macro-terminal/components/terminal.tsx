"use client";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowDown,
  ArrowRight,
  ArrowUp,
  Bell,
  Check,
  ExternalLink,
  Globe2,
  Layers3,
  Radio,
  Search,
  Settings2,
  ShieldCheck,
  SlidersHorizontal,
  TerminalSquare,
  X,
  Zap,
} from "lucide-react";
import type { Asset, NewsEvent, Preferences, SourceStatus } from "@/core/types";
import type { MarketQuote } from "@/server/market";
import { DEFAULT_PREFERENCES } from "@/core/demo";
import { ASSET_PAGES } from "@/config/assets";
import { priority } from "@/core/alerts";
import { SettingsPanel } from "./settings-panel";

const FILTERS = ["ALL", "NASDAQ", "GOLD", "SILVER", "OIL", "NATGAS", "USD", "RATES", "GEOPOLITICS"];
type Status = { mode: "demo" | "live"; worker: boolean; sources: SourceStatus[] };
type FeedMode = "all" | "important";
const time = (value: string) => new Date(value).toLocaleTimeString("en-GB", { hour12: false });
function filterMatches(e: NewsEvent, filter: string) {
  if (filter === "ALL") return true;
  if (filter === "OIL") return e.assets.includes("WTI") || e.assets.includes("BRENT");
  if (filter === "USD") return e.assets.includes("DXY");
  if (filter === "RATES") return e.categories.includes("RATES");
  if (filter === "GEOPOLITICS") return e.categories.includes("GEOPOLITICS");
  return e.assets.some((a) => a === filter);
}
function Impact({ event }: { event: NewsEvent }) {
  return (
    <div className="impact-row">
      <span className="micro-label">INITIAL IMPACT</span>
      {event.direction.slice(0, 4).map((d) => (
        <span key={d.asset} className={`impact ${d.direction}`}>
          {d.asset}
          {d.basis === "yield" ? " yield" : ""}
          {d.direction === "bullish" ? (
            <ArrowUp size={12} />
          ) : d.direction === "bearish" ? (
            <ArrowDown size={12} />
          ) : (
            <span>↔</span>
          )}
        </span>
      ))}
      {!event.direction.length && <span className="muted tiny">Uncertain</span>}
    </div>
  );
}
export function Terminal({ assetPage }: { assetPage?: { asset: Asset; title: string; drivers: string[] } }) {
  const [events, setEvents] = useState<NewsEvent[]>([]),
    [searchResults, setSearchResults] = useState<NewsEvent[] | null>(null);
  const [query, setQuery] = useState(""),
    [filter, setFilter] = useState("ALL"),
    [feedMode, setFeedMode] = useState<FeedMode>("all");
  const [preferences, setPreferences] = useState<Preferences>(DEFAULT_PREFERENCES),
    [status, setStatus] = useState<Status | null>(null);
  const [quotes, setQuotes] = useState<MarketQuote[]>([]),
    [connected, setConnected] = useState(false),
    [now, setNow] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null),
    [settings, setSettings] = useState(false);
  const [error, setError] = useState(""),
    [loaded, setLoaded] = useState(false),
    [login, setLogin] = useState(false),
    [password, setPassword] = useState("");
  const [notificationPermission, setNotificationPermission] = useState("default"),
    [toast, setToast] = useState<NewsEvent | null>(null);
  const [sessionVersion, setSessionVersion] = useState(0),
    [generating, setGenerating] = useState(false);
  const notified = useRef(new Set<string>());
  const searchInput = useRef<HTMLInputElement>(null);
  const reloadSettings = useCallback(async () => {
    const response = await fetch("/api/settings");
    if (response.ok) setPreferences(await response.json());
  }, []);

  useEffect(() => {
    setNow(new Date().toLocaleTimeString("en-GB", { hour12: false }));
    const timer = setInterval(() => setNow(new Date().toLocaleTimeString("en-GB", { hour12: false })), 1000);
    if ("Notification" in window) setNotificationPermission(Notification.permission);
    try {
      notified.current = new Set(JSON.parse(sessionStorage.getItem("macro-notified") ?? "[]"));
    } catch {
      /* fresh session */
    }
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    let alive = true,
      stream: EventSource | undefined;
    async function loadStatus() {
      try {
        const response = await fetch("/api/status");
        if (response.status === 401) {
          setLogin(true);
          return;
        }
        const value = await response.json();
        if (alive) setStatus(value);
      } catch {
        if (alive) setConnected(false);
      }
    }
    async function boot() {
      void loadStatus();
      try {
        const response = await fetch("/api/events");
        if (response.status === 401) {
          setLogin(true);
          return;
        }
        if (!response.ok) throw new Error("뉴스 저장소에 연결할 수 없습니다. DB와 환경변수를 확인하세요.");
        const data = await response.json();
        if (!alive) return;
        setEvents(data.events);
        setLoaded(true);
        setError("");
        await reloadSettings();
        await loadStatus();
        const market = await fetch("/api/market");
        if (market.ok && alive) setQuotes((await market.json()).quotes);
        if (!alive) return;
        stream = new EventSource("/api/stream");
        stream.onopen = () => {
          if (alive) setConnected(true);
        };
        stream.onerror = () => {
          if (alive) setConnected(false);
        };
        stream.addEventListener("heartbeat", () => {
          if (alive) {
            setConnected(true);
            setError("");
          }
        });
        stream.addEventListener("status", () => {
          if (alive) setConnected(false);
        });
        stream.addEventListener("news", (event) => {
          const data = JSON.parse((event as MessageEvent).data) as {
            events: NewsEvent[];
            alerts: string[];
            snapshot: boolean;
          };
          if (!alive) return;
          setEvents(data.events);
          for (const id of data.alerts) {
            if (notified.current.has(id)) continue;
            const news = data.events.find((e) => e.id === id);
            if (!news) continue;
            notified.current.add(id);
            setToast(news);
            try {
              sessionStorage.setItem("macro-notified", JSON.stringify([...notified.current].slice(-500)));
            } catch {
              /* storage disabled */
            }
            if ("Notification" in window && Notification.permission === "granted") {
              const notice = new Notification(`${priority(news.importanceScore)} · ${news.importanceScore}`, {
                body: news.headline,
                tag: news.id,
              });
              notice.onclick = () => {
                window.focus();
                setSelectedId(news.id);
                notice.close();
              };
            }
          }
        });
      } catch (err) {
        if (alive) setError(err instanceof Error ? err.message : "연결 실패");
      }
    }
    void boot();
    const interval = setInterval(() => {
      void loadStatus();
    }, 15000);
    return () => {
      alive = false;
      stream?.close();
      clearInterval(interval);
    };
  }, [sessionVersion, reloadSettings]);
  useEffect(() => {
    if (!query.trim()) {
      setSearchResults(null);
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const response = await fetch(`/api/events?q=${encodeURIComponent(query)}`, {
          signal: controller.signal,
        });
        if (!response.ok) throw new Error();
        setSearchResults((await response.json()).events);
      } catch {
        if (!controller.signal.aborted) setError("검색에 실패했습니다. 다시 시도하세요.");
      }
    }, 250);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query, events]);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 8000);
    return () => clearTimeout(timer);
  }, [toast]);
  useEffect(() => {
    const listener = (e: KeyboardEvent) => {
      const typing =
        e.target instanceof HTMLElement &&
        (e.target.matches("input, textarea, select") || e.target.isContentEditable);
      if (e.key === "/" && !typing) {
        e.preventDefault();
        searchInput.current?.focus();
      }
      if (e.key === "Escape") {
        setSelectedId(null);
        setSettings(false);
      }
    };
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);

  const feedCounts = useMemo(() => {
    const candidates = searchResults ?? events;
    const scoreEligible = candidates.filter(
      (event) => feedMode === "all" || (event.alertScore ?? event.importanceScore) >= preferences.threshold,
    );
    const visible = scoreEligible.filter(
      (event) => (!assetPage || event.assets.includes(assetPage.asset)) && filterMatches(event, filter),
    );
    return {
      candidates,
      visible,
      hiddenByImportance: feedMode === "important" ? candidates.length - scoreEligible.length : 0,
      hiddenByAssetOrCategory: scoreEligible.length - visible.length,
    };
  }, [events, searchResults, feedMode, preferences.threshold, assetPage, filter]);
  const visible = feedCounts.visible;
  const selected = [...events, ...(searchResults ?? [])].find((e) => e.id === selectedId);
  const critical = events.filter((e) => e.importanceScore >= 90);
  const confirmed = events.filter((e) => new Set(e.items.map((i) => i.source)).size > 1);
  const sourceLive =
    status?.mode === "live" &&
    status.worker &&
    status.sources.length === 2 &&
    status.sources.every((s) => s.state === "connected" || s.state === "stale") &&
    connected;
  const sourceRecovering = status?.sources.some((source) => source.state === "stale") ?? false;
  async function enableNotifications() {
    if (!("Notification" in window)) {
      setError("이 브라우저에서는 알림을 지원하지 않습니다.");
      return;
    }
    setNotificationPermission(await Notification.requestPermission());
  }
  async function generate() {
    setGenerating(true);
    try {
      const response = await fetch("/api/demo", { method: "POST" });
      if (!response.ok) throw new Error();
    } catch {
      setError("데모 이벤트 생성에 실패했습니다.");
    } finally {
      setGenerating(false);
    }
  }
  async function signIn(e: React.FormEvent) {
    e.preventDefault();
    const response = await fetch("/api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password }),
    });
    if (response.ok) {
      setLogin(false);
      setPassword("");
      setError("");
      setSessionVersion((v) => v + 1);
    } else setError((await response.json()).error);
  }
  return (
    <div className="terminal-shell">
      <aside className="rail">
        <Link href="/" className="brand-mark" aria-label="Macro Terminal home">
          <Activity size={23} />
        </Link>
        <Link href="/" className="rail-link active" aria-label="News feed">
          <Layers3 size={20} />
        </Link>
        <Link href="/news-debug" className="rail-link" aria-label="News debug">
          <TerminalSquare size={20} />
        </Link>
        <button className="rail-link" aria-label="Alert settings" onClick={() => setSettings(true)}>
          <Bell size={20} />
        </button>
        <div className="rail-bottom">
          <span className="avatar">MT</span>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <Link href="/" className="wordmark">
            MACRO<span>TERMINAL</span>
            <span className="version">/ 01</span>
          </Link>
          <div className="header-right">
            <span className={`status-pill ${sourceLive ? "live" : "demo"}`}>
              <span className="status-dot" />
              {sourceLive
                ? sourceRecovering
                  ? "LIVE · RECOVERING"
                  : "LIVE"
                : status?.mode === "demo"
                  ? "DEMO"
                  : "TELEGRAM SOURCE OFFLINE"}
            </span>
            <span className="clock">
              {now || "--:--:--"}
              <small>LOCAL</small>
            </span>
            <button className="icon-button" onClick={() => setSettings(true)} aria-label="Open settings">
              <Settings2 size={17} />
            </button>
          </div>
        </header>
        <nav className="page-nav">
          <Link className={!assetPage ? "selected" : ""} href="/">
            News intelligence
          </Link>
          <Link href="/public-news">공개 뉴스</Link>
          {Object.entries(ASSET_PAGES).map(([slug, a]) => (
            <Link
              className={assetPage?.asset === a.asset ? "selected" : ""}
              href={`/asset/${slug}`}
              key={slug}
            >
              {a.title}
            </Link>
          ))}
          <Link href="/news-debug" className="debug-nav">
            Engine diagnostics <ArrowRight size={13} />
          </Link>
        </nav>
        <main className="main-content">
          <section className="page-heading">
            <div>
              <div className="eyebrow">
                <span />
                THE SIGNAL IN THE NOISE
              </div>
              <h1>
                {assetPage ? `${assetPage.title} macro drivers` : "Macro news intelligence"}
                <span className="heading-dot">.</span>
              </h1>
              <p>시장에 영향을 주는 뉴스, 중요한 변화부터.</p>
            </div>
            <div className="heading-actions">
              {status?.mode === "demo" && (
                <button className="button subtle" onClick={generate} disabled={generating}>
                  <Zap size={14} />
                  {generating ? "GENERATING…" : "GENERATE DEMO EVENT"}
                </button>
              )}
              <button
                className={`button ${notificationPermission === "granted" ? "enabled" : "primary"}`}
                onClick={enableNotifications}
              >
                <Bell size={14} />
                {notificationPermission === "granted"
                  ? "NOTIFICATIONS ON"
                  : notificationPermission === "denied"
                    ? "NOTIFICATIONS BLOCKED"
                    : "ENABLE ALERTS"}
              </button>
            </div>
          </section>
          {assetPage && (
            <div className="drivers">
              <span className="micro-label">{assetPage.asset} MACRO DRIVERS</span>
              {assetPage.drivers.map((d) => (
                <button key={d} onClick={() => setQuery(d)}>
                  {d}
                  <ArrowRight size={12} />
                </button>
              ))}
            </div>
          )}
          <div className="session-strip">
            <div>
              <Globe2 size={14} />
              <span>{status?.mode === "demo" ? "DEMO WORKSPACE" : "PERSONAL WORKSPACE"}</span>
              <span className="divider-dot">·</span>
              <span className="muted">
                {status?.mode === "demo"
                  ? "합성 뉴스 · 실제 시세 아님"
                  : "Official Telegram MTProto user API · authorized channels"}
              </span>
            </div>
            <span className="muted tiny">{connected ? "STREAM CONNECTED" : "CONNECTING / RECONNECTING"}</span>
          </div>
          {error && (
            <div className="error-banner" role="alert">
              {error}
              <button
                onClick={() => {
                  setError("");
                  setSessionVersion((v) => v + 1);
                }}
              >
                재시도
              </button>
            </div>
          )}
          <section className="stats-grid">
            <Stat
              title="MONITORED EVENTS"
              value={events.length.toString().padStart(2, "0")}
              note={`${events.reduce((n, e) => n + e.items.length, 0)} headlines processed`}
              icon={<Layers3 size={16} />}
            />
            <Stat
              title="CRITICAL SIGNALS"
              value={critical.length.toString().padStart(2, "0")}
              note="Importance score ≥ 90"
              tone="red"
              icon={<Zap size={16} />}
            />
            <Stat
              title="MULTI-SOURCE"
              value={confirmed.length.toString().padStart(2, "0")}
              note="Both channels reporting"
              tone="green"
              icon={<ShieldCheck size={16} />}
            />
            <Stat
              title="ALERT THRESHOLD"
              value={`${preferences.threshold}`}
              note="Customize your signal sensitivity"
              icon={<SlidersHorizontal size={16} />}
              onClick={() => setSettings(true)}
            />
          </section>
          <div className="content-grid">
            <section className="feed-panel">
              <div className="panel-heading">
                <div className="panel-title">
                  <Radio size={16} />
                  <h2>{feedMode === "all" ? "ALL FEED" : "IMPORTANT / ALERT FEED"}</h2>
                  <span className="count">{visible.length}</span>
                </div>
                <span className="tiny muted">LATEST FIRST</span>
              </div>
              <div className="feed-mode-tabs" role="tablist" aria-label="News feed mode">
                <button
                  type="button"
                  role="tab"
                  aria-selected={feedMode === "all"}
                  className={feedMode === "all" ? "active" : ""}
                  onClick={() => setFeedMode("all")}
                >
                  <strong>ALL FEED</strong>
                  <small>Every received Telegram headline</small>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={feedMode === "important"}
                  className={feedMode === "important" ? "active" : ""}
                  onClick={() => setFeedMode("important")}
                >
                  <strong>IMPORTANT / ALERT FEED</strong>
                  <small>Alert score {preferences.threshold}+</small>
                </button>
              </div>
              <div className="feed-toolbar">
                <div className="search-box">
                  <Search size={15} />
                  <input
                    ref={searchInput}
                    aria-label="Search news"
                    placeholder="Search Iran, Fed, OPEC, CPI…"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                  />
                  {query && (
                    <button aria-label="Clear search" onClick={() => setQuery("")}>
                      <X size={13} />
                    </button>
                  )}
                  <kbd>/</kbd>
                </div>
              </div>
              <div className="asset-filters">
                {FILTERS.map((f) => (
                  <button key={f} className={filter === f ? "active" : ""} onClick={() => setFilter(f)}>
                    {f}
                  </button>
                ))}
              </div>
              <div className="feed-visibility" aria-live="polite">
                <span>Received: {events.length}</span>
                <span>Visible: {visible.length}</span>
                <span>Hidden by importance: {feedCounts.hiddenByImportance}</span>
                <span>Hidden by asset/category: {feedCounts.hiddenByAssetOrCategory}</span>
                {searchResults && <span>Search matches: {feedCounts.candidates.length}</span>}
              </div>
              <div className="feed-list">
                {!loaded && !login ? (
                  <div className="empty-state">
                    <Activity className="pulse" />
                    <h3>Connecting to the terminal</h3>
                    <p>뉴스와 분석 결과를 불러오는 중입니다.</p>
                  </div>
                ) : visible.length ? (
                  visible.map((event) => (
                    <NewsCard
                      key={event.id}
                      event={event}
                      keywords={preferences.keywords}
                      onClick={() => setSelectedId(event.id)}
                    />
                  ))
                ) : (
                  <div className="empty-state">
                    <Search size={28} />
                    <h3>No matching signals</h3>
                    <p>
                      {status?.mode === "live" && !events.length
                        ? "수집 봇과 워커를 연결하면 뉴스가 표시됩니다."
                        : "검색어 또는 필터를 조정하세요."}
                    </p>
                    <button
                      className="button"
                      onClick={() => {
                        setQuery("");
                        setFilter("ALL");
                        setFeedMode("all");
                      }}
                    >
                      Reset filters
                    </button>
                  </div>
                )}
              </div>
              <div className="feed-footer">
                <span>
                  <span className={`status-dot ${connected ? "green" : ""}`} />
                  {connected ? "SSE CONNECTED" : "RECONNECTING"}
                </span>
                <span>RECENT 150 EVENTS · SEARCH ALL STORED NEWS</span>
              </div>
            </section>
            <aside className="right-sidebar">
              <section className="context-panel">
                <div className="panel-heading">
                  <div className="panel-title">
                    <Activity size={15} />
                    <h2>MARKET CONTEXT</h2>
                  </div>
                  <span className="mock-badge">MOCK</span>
                </div>
                <p className="context-caption">Illustrative snapshot · not live prices</p>
                {quotes.map((q, i) => (
                  <div className="quote-row" key={q.symbol}>
                    <div>
                      <strong>{q.symbol}</strong>
                      <small>{q.label}</small>
                    </div>
                    <Sparkline up={q.change >= 0} index={i} />
                    <div className="quote-value">
                      <strong>
                        {q.unit === "$" ? "$" : ""}
                        {q.value.toLocaleString("en-US", {
                          minimumFractionDigits: 2,
                          maximumFractionDigits: 2,
                        })}
                        {q.unit === "%" ? "%" : ""}
                      </strong>
                      <small className={q.change >= 0 ? "up" : "down"}>
                        {q.change >= 0 ? "+" : ""}
                        {q.change.toFixed(2)}
                        {q.symbol.startsWith("UST") ? " pp" : "%"}
                      </small>
                    </div>
                  </div>
                ))}
                <div className="panel-footnote">Sample as of 2024-04-15 · provider interface ready</div>
              </section>
              <section className="watch-panel">
                <div className="panel-heading">
                  <div className="panel-title">
                    <span className="amber-dot" />
                    <h2>KEYWORD WATCHLIST</h2>
                  </div>
                  <button className="text-button" onClick={() => setSettings(true)}>
                    EDIT
                  </button>
                </div>
                <div className="keyword-cloud">
                  {preferences.keywords.map((k) => (
                    <button key={k} onClick={() => setQuery(k)}>
                      {k}
                      <span>
                        {
                          events.filter((e) =>
                            e.items.some((i) => i.body.toLowerCase().includes(k.toLowerCase())),
                          ).length
                        }
                      </span>
                    </button>
                  ))}
                </div>
                <p className="panel-footnote">Watched keywords are highlighted in your feed.</p>
              </section>
              <section className="sources-panel">
                <div className="panel-heading">
                  <div className="panel-title">
                    <Globe2 size={15} />
                    <h2>INTELLIGENCE SOURCES</h2>
                  </div>
                  <span className="count">02</span>
                </div>
                {status?.sources.map((s, i) => (
                  <div className="source-row" key={s.source}>
                    <span className={`source-icon source-${i}`}>{i ? "FJ" : "WB"}</span>
                    <div>
                      <strong>{s.source}</strong>
                      <small title={s.detail}>
                        {s.state === "demo"
                          ? "Synthetic data"
                          : s.state === "connected"
                            ? "MTProto synced"
                            : s.state === "stale"
                              ? `${s.missingCount ?? "?"} pending recovery`
                              : "Access / connection required"}
                      </small>
                      {s.state !== "demo" && (
                        <span className="source-health-detail">
                          Received {s.lastReceivedMessageId ?? "—"} @ {s.lastReceivedAt ? time(s.lastReceivedAt) : "—"}
                          <br />
                          Latest {s.latestKnownChannelMessageId ?? "—"} · Resolved {s.resolved ? "yes" : "no"}
                          <br />
                          Gap {s.missingCount ?? "—"} · Backfill {s.lastBackfillAt ? time(s.lastBackfillAt) : "—"}
                        </span>
                      )}
                    </div>
                    <span
                      className={`status-dot ${s.state === "connected" ? "green" : s.state === "stale" ? "amber" : ""}`}
                    />
                  </div>
                ))}
                <div className="source-note">
                  <ShieldCheck size={14} />
                  <span>
                    Two-channel agreement raises reporting confidence. It does not independently verify a
                    claim.
                  </span>
                </div>
              </section>
              <div className="interpretation-note">
                <span className="micro-label">READ THE SIGNAL, KEEP THE CONTEXT</span>
                <p>방향성은 초기 거시경제 해석입니다. 실제 반응은 포지셔닝과 기존 기대에 따라 달라집니다.</p>
              </div>
            </aside>
          </div>
          <footer className="site-footer">
            <span>
              MACRO TERMINAL <span className="muted">/ NEWS INTELLIGENCE</span>
            </span>
            <span>
              WALTER BLOOMBERG + FINANCIALJUICE<span className="divider-dot">·</span>RULE ENGINE V1
            </span>
          </footer>
        </main>
      </div>
      {selected && (
        <EventDetail
          event={selected}
          related={events
            .filter(
              (e) =>
                e.id !== selected.id &&
                e.publishedAt < selected.publishedAt &&
                e.assets.some((a) => selected.assets.includes(a)),
            )
            .slice(0, 4)}
          onClose={() => setSelectedId(null)}
          onSelect={setSelectedId}
        />
      )}
      {settings && (
        <SettingsPanel
          value={preferences}
          onClose={() => setSettings(false)}
          onSave={setPreferences}
          demo={status?.mode === "demo"}
        />
      )}
      {toast && (
        <div className="alert-toast" role="status">
          <div>
            <Zap size={16} />
            <strong>
              {priority(toast.alertScore ?? toast.importanceScore)} · {toast.alertScore ?? toast.importanceScore}
            </strong>
            <button aria-label="Dismiss alert" onClick={() => setToast(null)}>
              <X size={15} />
            </button>
          </div>
          <button
            onClick={() => {
              setSelectedId(toast.id);
              setToast(null);
            }}
          >
            {toast.headline}
            <ArrowRight size={15} />
          </button>
        </div>
      )}
      {login && (
        <div className="modal-backdrop">
          <form className="login-panel" onSubmit={signIn}>
            <div className="eyebrow">PERSONAL TERMINAL</div>
            <h2>Connect to your workspace</h2>
            <p>환경변수에 설정한 터미널 비밀번호를 입력하세요.</p>
            <label>
              Terminal password
              <input
                type="password"
                autoFocus
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            {error && <p className="down">{error}</p>}
            <button className="button primary" type="submit">
              CONNECT <ArrowRight size={15} />
            </button>
          </form>
        </div>
      )}
    </div>
  );
}

function Stat({
  title,
  value,
  note,
  tone = "",
  icon,
  onClick,
}: {
  title: string;
  value: string;
  note: string;
  tone?: string;
  icon: React.ReactNode;
  onClick?: () => void;
}) {
  return (
    <div className={`stat-card ${tone}`}>
      <div className="stat-label">
        {title}
        {icon}
      </div>
      <div className="stat-value">
        {value}
        <span>{tone === "red" ? "HIGH IMPACT" : tone === "green" ? "CONFIRMED" : ""}</span>
        {onClick && (
          <button aria-label="Edit alert threshold" className="icon-button" onClick={onClick}>
            <Settings2 size={15} />
          </button>
        )}
      </div>
      <div className="stat-note">{note}</div>
    </div>
  );
}
function NewsCard({
  event,
  keywords,
  onClick,
}: {
  event: NewsEvent;
  keywords: string[];
  onClick: () => void;
}) {
  const sources = [...new Set(event.items.map((i) => i.source))];
  const watched = keywords.filter((k) =>
    event.items.some((i) => i.body.toLowerCase().includes(k.toLowerCase())),
  );
  return (
    <button className={`news-card ${event.importanceScore >= 90 ? "critical" : ""}`} onClick={onClick}>
      <div className="news-time">
        <span>{time(event.publishedAt)}</span>
        <small>
          {new Date(event.publishedAt).toLocaleDateString("en-GB", { day: "2-digit", month: "short" })}
        </small>
        <div
          className={`score ${event.importanceScore >= 90 ? "critical" : event.importanceScore >= 80 ? "high" : "normal"}`}
        >
          {event.importanceScore}
          <small>IMPACT</small>
        </div>
      </div>
      <div className="news-content">
        <div className="news-meta">
          {event.isBreaking && (
            <span className="breaking">
              <Zap size={10} />
              BREAKING
            </span>
          )}
          <span className="category-label">
            {event.eventType} · {event.categories.slice(0, 2).join(" / ") || "GENERAL"}
          </span>
          {watched.length > 0 && (
            <span className="watched" title={watched.join(", ")}>
              <span className="amber-dot" />
              WATCHLIST
            </span>
          )}
        </div>
        <h3>{highlight(event.headline, watched)}</h3>
        <div className="news-sources">
          {sources.map((source, i) => (
            <span key={source}>
              {i > 0 && <span className="divider-dot">·</span>}
              {source}
            </span>
          ))}
          {sources.length > 1 && (
            <span className="confirmed">
              <Check size={11} />2 SOURCES REPORTING
            </span>
          )}
        </div>
        <div className="news-assets">
          {event.assets.slice(0, 6).map((a) => (
            <span key={a}>{a}</span>
          ))}
          {event.assets.length > 6 && <span>+{event.assets.length - 6}</span>}
        </div>
        <div className="news-bottom">
          <Impact event={event} />
          <span className={`confidence ${event.confidence >= 80 ? "high" : ""}`}>
            <ShieldCheck size={12} />
            {event.confidence >= 80 ? "HIGH" : "MEDIUM"}
            <span>{event.confidence}/100</span>
          </span>
        </div>
      </div>
      <ArrowRight className="card-arrow" size={15} />
    </button>
  );
}
function highlight(text: string, words: string[]) {
  if (!words.length) return text;
  const escaped = words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  return text
    .split(new RegExp(`(${escaped.join("|")})`, "ig"))
    .map((part, i) =>
      words.some((w) => w.toLowerCase() === part.toLowerCase()) ? <mark key={i}>{part}</mark> : part,
    );
}
function Sparkline({ up, index }: { up: boolean; index: number }) {
  const points = Array.from(
    { length: 16 },
    (_, i) => `${i * 4},${18 + Math.sin(i * 1.7 + index) * 5 + (up ? -i / 2 : i / 2)}`,
  ).join(" ");
  return (
    <svg className={`sparkline ${up ? "up" : "down"}`} viewBox="0 0 62 34" aria-hidden="true">
      <polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.3" />
    </svg>
  );
}
function EventDetail({
  event,
  related,
  onClose,
  onSelect,
}: {
  event: NewsEvent;
  related: NewsEvent[];
  onClose: () => void;
  onSelect: (id: string) => void;
}) {
  const closeButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    closeButton.current?.focus();
  }, []);
  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <section
        className="detail-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="event-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="drawer-header">
          <span className="micro-label">EVENT INTELLIGENCE</span>
          <button ref={closeButton} className="icon-button" aria-label="Close detail" onClick={onClose}>
            <X size={20} />
          </button>
        </div>
        <div className="detail-content">
          <div className="detail-meta">
            <span className="score-inline">{event.importanceScore} / 100</span>
            {event.isBreaking && <span className="breaking">BREAKING</span>}
            <span className="tiny muted">{time(event.publishedAt)}</span>
          </div>
          <h2 id="event-title">{event.headline}</h2>
          <div className="news-assets">
            {event.assets.map((a) => (
              <span key={a}>{a}</span>
            ))}
          </div>
          <section>
            <h3>WHY IT MATTERS</h3>
            <p>{event.whyItMatters}</p>
          </section>
          <section>
            <h3>LIKELY MACRO TRANSMISSION</h3>
            <p className="transmission">{event.transmission}</p>
            <Impact event={event} />
            <p className="tiny muted">
              Direction confidence:{" "}
              {event.direction.some((d) => d.confidence === "medium") ? "Medium" : "Low / uncertain"}. UST
              arrows refer to yields, not bond prices.
            </p>
          </section>
          <section>
            <h3>
              ORIGINAL HEADLINES <span>{event.items.length}</span>
            </h3>
            {event.items.map((item) => (
              <div className="original-item" key={item.id}>
                <div>
                  <strong>{item.source}</strong>
                  <a
                    href={item.sourceUrl}
                    target="_blank"
                    rel="noreferrer"
                    aria-label={`Open ${item.source} original`}
                  >
                    <ExternalLink size={13} />
                  </a>
                </div>
                <p>{item.body}</p>
                <small>
                  {time(item.publishedAt)} · Similarity {item.similarity.toFixed(2)}
                  {item.externalId.startsWith("demo") || item.externalId.startsWith("mock")
                    ? " · SYNTHETIC"
                    : ""}
                </small>
              </div>
            ))}
          </section>
          <section>
            <h3>
              REPORTING CONFIDENCE <span>{event.confidence}/100</span>
            </h3>
            <div className="confidence-meter">
              <span style={{ width: `${event.confidence}%` }} />
            </div>
            <p className="tiny muted">
              두 채널의 보도 일치도에 기반한 휴리스틱입니다. 독립적인 사실 검증 확률은 아닙니다.
            </p>
          </section>
          <section>
            <h3>RELATED PREVIOUS HEADLINES</h3>
            {related.length ? (
              related.map((e) => (
                <button className="related-item" key={e.id} onClick={() => onSelect(e.id)}>
                  <span>{e.headline}</span>
                  <ArrowRight size={14} />
                </button>
              ))
            ) : (
              <p className="muted tiny">No related earlier events in this window.</p>
            )}
          </section>
          <Link href={`/news-debug?event=${encodeURIComponent(event.id)}`} className="button subtle">
            <TerminalSquare size={14} />
            VIEW SCORE BREAKDOWN
            <ArrowRight size={14} />
          </Link>
          <p className="detail-disclaimer">일반적인 초기 시장 해석이며 확정적인 매매 신호가 아닙니다.</p>
        </div>
      </section>
    </div>
  );
}
