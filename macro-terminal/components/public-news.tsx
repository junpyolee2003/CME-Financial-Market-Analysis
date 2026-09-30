"use client";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { Activity, ArrowLeft, ExternalLink, RefreshCw, Clock3, Globe2 } from "lucide-react";
import { SOURCES } from "@/config/sources";
import {
  PUBLIC_FEED_REFRESH_MS,
  PUBLIC_SNAPSHOT_STALE_MS,
  publicSnapshotSchema,
  type PublicSnapshot,
} from "@/core/public-news";
import { TelegramPost } from "./telegram-post";

export function PublicNews() {
  const [snapshot, setSnapshot] = useState<PublicSnapshot | null>(null);
  const [filter, setFilter] = useState("ALL");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [now, setNow] = useState(0);
  const [checkedAt, setCheckedAt] = useState<string | null>(null);
  const etag = useRef("");
  const inFlight = useRef(false);
  const refresh = useCallback(async (signal?: AbortSignal) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setLoading(true);
    try {
      const response = await fetch("/api/public-news", {
        headers: etag.current ? { "If-None-Match": etag.current } : {},
        signal,
        cache: "no-store",
      });
      if (response.status !== 304) {
        if (!response.ok) throw new Error("게시물 목록을 불러올 수 없습니다.");
        const data = publicSnapshotSchema.parse(await response.json());
        if (signal?.aborted) return;
        etag.current = response.headers.get("etag") ?? "";
        setSnapshot(data);
      }
      setCheckedAt(new Date().toISOString());
      setError("");
    } catch {
      if (!signal?.aborted) setError("사이트의 게시물 목록 갱신에 실패했습니다. 이전 목록을 유지합니다.");
    } finally {
      inFlight.current = false;
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setNow(Date.now());
    void refresh(controller.signal);
    const timer = setInterval(() => {
      setNow(Date.now());
      if (!document.hidden) void refresh(controller.signal);
    }, PUBLIC_FEED_REFRESH_MS);
    const onVisible = () => {
      if (!document.hidden) void refresh(controller.signal);
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      controller.abort();
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [refresh]);
  const stale = snapshot && now - Date.parse(snapshot.observedAt) > PUBLIC_SNAPSHOT_STALE_MS;
  const posts =
    snapshot?.posts.filter((post) => filter === "ALL" || post.assets.some((a) => a === filter)) ?? [];
  return (
    <main className="public-page">
      <header className="public-topbar">
        <Link href="/" className="wordmark">
          <Activity size={19} />
          MACRO<span>TERMINAL</span>
        </Link>
        <Link href="/" className="button subtle">
          <ArrowLeft size={14} />
          분석 대시보드
        </Link>
      </header>
      <section className="public-hero">
        <div>
          <div className="eyebrow">
            <Globe2 size={13} />
            PUBLIC CHANNEL OBSERVATIONS
          </div>
          <h1>
            공개 뉴스, 원문 그대로<span className="heading-dot">.</span>
          </h1>
          <p>Walter Bloomberg · FinancialJuice에서 확인한 실제 게시물을 Telegram 공식 위젯으로 표시합니다.</p>
        </div>
        <span className="status-pill demo">
          <span className="status-dot" />
          PUBLIC SNAPSHOT
        </span>
      </section>
      <div className={`public-freshness ${stale ? "stale" : ""}`}>
        <Clock3 size={17} />
        <div>
          <strong>
            공개 페이지 확인:{" "}
            {snapshot ? new Date(snapshot.observedAt).toLocaleString("ko-KR") : "불러오는 중"}
          </strong>
          <p>
            {stale
              ? "이 목록은 확인 후 15분이 지났습니다. 최신 뉴스 목록으로 간주하지 마세요."
              : "수동으로 확인한 시점의 목록입니다. 채널의 새 글을 자동 수집하는 상태는 아닙니다."}
          </p>
        </div>
        <button
          className="button subtle"
          disabled={loading}
          onClick={() => {
            void refresh();
          }}
        >
          <RefreshCw size={13} />
          목록 확인
        </button>
      </div>
      <div className="public-controls">
        <div className="asset-filters">
          {["ALL", "NASDAQ", "WTI", "BRENT", "NATGAS", "COMMODITIES"].map((value) => (
            <button className={filter === value ? "active" : ""} key={value} onClick={() => setFilter(value)}>
              {value}
            </button>
          ))}
        </div>
        <span>{posts.length} POSTS · 수집 시각순 정렬 아님</span>
      </div>
      {error && (
        <p className="error-banner" role="alert">
          {error}
        </p>
      )}
      <div className="public-grid">
        {posts.map((post) => (
          <article className="public-post" key={`${post.sourceId}/${post.messageId}`}>
            <div className="public-post-heading">
              <span className="public-source-avatar">{post.sourceId === "FinancialJuice" ? "FJ" : "WB"}</span>
              <div>
                <strong>{SOURCES[post.sourceId].name}</strong>
                <small>PUBLIC POST · #{post.messageId}</small>
              </div>
            </div>
            <h2>{post.label}</h2>
            <div className="news-assets">
              {post.assets.map((asset) => (
                <span key={asset}>{asset}</span>
              ))}
            </div>
            <p className="public-context">{post.context}</p>
            <TelegramPost post={post} />
          </article>
        ))}
      </div>
      {!snapshot && !error && <p className="empty-state">공개 게시물 목록을 불러오는 중입니다.</p>}
      {snapshot && !posts.length && <p className="empty-state">이 필터에 해당하는 공개 게시물이 없습니다.</p>}
      <section className="public-explanation">
        <h2>이 화면의 갱신 방식</h2>
        <div>
          <p>
            사이트는 새로 게시된 <strong>확인 목록</strong>을 3초마다 확인합니다. 이 간격은 Telegram 채널의
            수집 주기가 아닙니다. 위의 확인 시각은 목록 작성 시각이고, 각 기사 게시 시각은 원문 위젯에서
            확인할 수 있습니다.
          </p>
          <p>
            원문은 Telegram에서 직접 표시합니다. 삭제·지역 제한·브라우저 차단 등으로 표시되지 않으면 원문
            링크를 이용하세요. 공개 열람을 뉴스 사실 검증으로 표시하지 않으며, 이 목록을 LIVE 피드나 자동
            알림에 섞지 않습니다.
          </p>
        </div>
        <p className="public-affiliation">
          FinancialJuice의 지정된 채널은 소개에서 공식 서비스와 관계없는 자동 재전송 피드라고 명시합니다.
        </p>
        <div className="public-source-links">
          {Object.entries(SOURCES).map(([id, source]) => (
            <a key={id} href={source.url} target="_blank" rel="noreferrer">
              {source.name} 공개 채널 <ExternalLink size={12} />
            </a>
          ))}
          <a href="https://core.telegram.org/widgets/post" target="_blank" rel="noreferrer">
            공식 임베드 안내 <ExternalLink size={12} />
          </a>
        </div>
      </section>
      <footer className="site-footer">
        <span>사이트 목록 확인 {checkedAt ? new Date(checkedAt).toLocaleTimeString("ko-KR") : "—"}</span>
        <span>NO ACCOUNT LOGIN · OFFICIAL TELEGRAM POST WIDGET</span>
      </footer>
    </main>
  );
}
