"use client";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { PRIMARY_WORKSPACES } from "@/config/navigation";
import { TITLE, ko, num } from "@/lib/presentation";
import { Evidence } from "./evidence";
export function TerminalShell({
  children,
  active,
}: {
  children: ReactNode;
  active: string;
}) {
  const [data, setData] = useState<any>(null),
    [drawer, setDrawer] = useState(""),
    [detail, setDetail] = useState<any>(null),
    [watch, setWatch] = useState("NQ, GC, SI, CL, NG");
  useEffect(() => {
    try {
      setWatch(localStorage.getItem("cme.watchlist") ?? "NQ, GC, SI, CL, NG");
    } catch {}
    const load = () =>
      void api.resource("/api/v1/dashboard/topbar").then((r) => {
        if (r.ok) setData(r.data);
      });
    load();
    const timer = setInterval(load, 60000);
    return () => clearInterval(timer);
  }, []);
  const open = (name: string, path?: string) => {
    setDrawer(name);
    setDetail(null);
    if (path)
      void api
        .resource(path)
        .then((r) => setDetail(r.ok ? r.data : { 상태: "분석 API 연결 실패" }));
  };
  return (
    <div className="terminal-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">CME</span>
          <strong>{TITLE}</strong>
        </div>
        <div className="ticker-strip">
          {Object.entries({
            ...Object.fromEntries(
              ["NQ", "GC", "SI", "CL", "NG", "DGS2", "DGS10", "DXY", "VIX"].map(
                (x) => [x, { value: null, freshness_status: "UNAVAILABLE" }],
              ),
            ),
            ...data?.quotes,
            ...data?.context,
          }).map(([name, d]: [string, any]) => (
            <div
              className="ticker"
              key={name}
              title={`${d.source ?? "실제 시세 공급자 필요"} · ${d.source_timestamp ?? "시각 미확인"} · ${d.source_role}`}
            >
              <b title={name}>{ko(name)}</b>
              <span>
                {["NQ", "GC", "SI", "CL", "NG"].includes(name)
                  ? `실제 계약: ${num(d.value)}`
                  : num(d.value)}
              </span>
              <small>{ko(d.freshness_status)}</small>
            </div>
          ))}
        </div>
        <div className="system-pills">
          <span>
            현재 레짐 <b>{ko(data?.regime?.final_regime)}</b>
          </span>
          <span>
            위험 오버레이 <b>{ko(data?.regime?.risk_overlay)}</b>
          </span>
          <span>
            다음 주요 이벤트{" "}
            <b>
              {data?.next_verified_event
                ? `${data.next_verified_event.title_ko} · ${data.next_verified_event.scheduled_time_kst ?? data.next_verified_event.display_date} ${!data.next_verified_event.scheduled_at ? "시간 미정" : ""}`
                : "확인된 미래 주요 일정 없음 · 범위 확인 필요"}
            </b>
          </span>
          <Link href="/status">
            데이터 상태: 부분 연결
            <small>
              {["fred", "eia", "cftc", "sec"]
                .map(
                  (id) =>
                    `${id.toUpperCase()} ${data?.provider_summary?.find((p: any) => p.provider_id === id)?.operational ? "✓" : "△"}`,
                )
                .join(" · ")}{" "}
              · 미래 일정 △ · 실제 CME 시세 — · CME 옵션 —
            </small>
          </Link>
        </div>
      </header>
      <nav className="primary-nav" aria-label="주요 작업공간">
        {PRIMARY_WORKSPACES.map((item) => (
          <Link
            className={active === item.id ? "active" : ""}
            href={item.href}
            key={item.id}
          >
            {item.label}
          </Link>
        ))}
        <div className="nav-spacer" />
        {[
          ["실시간 이벤트", "/api/v1/calendar"],
          ["알림", "/api/v1/system/status"],
          ["포트폴리오", "/api/v1/portfolio/risk"],
          ["모델 상태", "/api/v1/models"],
          ["관심상품", ""],
          ["설정", ""],
        ].map(([name, path]) => (
          <button key={name} onClick={() => open(name, path)}>
            {name}
          </button>
        ))}
      </nav>
      <main>{children}</main>
      <footer>
        실제 계약·옵션 공급자가 없으면 값은 표시하지 않습니다. · 한국 표준시
      </footer>
      {drawer && (
        <aside className="event-drawer">
          <button onClick={() => setDrawer("")}>닫기</button>
          <h2>{drawer}</h2>
          {drawer === "관심상품" ? (
            <label>
              관심상품{" "}
              <input
                value={watch}
                onChange={(e) => {
                  setWatch(e.target.value);
                  localStorage.setItem("cme.watchlist", e.target.value);
                }}
              />
            </label>
          ) : drawer === "설정" ? (
            <>
              <p>표시 시간대: Asia/Seoul · 한국어</p>
              <p>
                API 키는 프로젝트의 .env에서 설정합니다. 브라우저에 비밀키를
                저장하지 않습니다.
              </p>
              <button
                onClick={() => {
                  localStorage.removeItem("cme.watchlist");
                  setWatch("NQ, GC, SI, CL, NG");
                }}
              >
                관심상품 초기화
              </button>
            </>
          ) : (
            <>
              {drawer === "실시간 이벤트" && (
                <p>
                  실시간 뉴스 공급자 미연결 · 검증된 공식 일정과 소스별 범위를
                  확인하세요
                </p>
              )}
              <Evidence value={detail} />
            </>
          )}
        </aside>
      )}
    </div>
  );
}
