"use client";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { PRIMARY_WORKSPACES } from "@/config/navigation";
import { TITLE, ko, num } from "@/lib/presentation";
import { Evidence } from "./evidence";
import { AlertRuntime, TOOL_COMPONENTS } from "./workstation-tools";
import {
  readPreferences,
  subscribePreferences,
  type UserPreferences,
} from "@/lib/preferences";

const COMMANDS = [
  ...[
    ["NQ / MNQ", "/assets?asset=NQ"],
    ["GC / MGC", "/assets?asset=GC"],
    ["SI / SIL", "/assets?asset=SI"],
    ["CL / MCL", "/assets?asset=CL"],
    ["NG / MNG", "/assets?asset=NG"],
  ],
  ...[
    ["미국 CPI", "/calendar?q=CPI"],
    ["미국 PPI", "/calendar?q=PPI"],
    ["미국 PCE", "/calendar?q=PCE"],
    ["미국 고용 NFP", "/calendar?q=PAYEMS"],
    ["FOMC", "/calendar?q=FOMC"],
    ["EIA 에너지", "/calendar?q=EIA"],
    ["CFTC 포지셔닝", "/calendar?q=CFTC"],
  ],
  ...[
    ["미국채 2년 DGS2", "/?series=DGS2"],
    ["미국채 10년 DGS10", "/?series=DGS10"],
    ["미국 실질금리 DFII10", "/?series=DFII10"],
    ["달러지수 DXY", "/?series=DXY"],
    ["VIX", "/?series=VIX"],
    ["VXN", "/?series=VXN"],
  ],
  ...[
    ["거래 검토서", "tool:거래 검토서"],
    ["시나리오 센터", "tool:시나리오 센터"],
    ["포트폴리오 모니터", "tool:포트폴리오"],
    ["거래 일지", "tool:거래 일지"],
    ["알림 센터", "tool:알림"],
    ["관심상품", "tool:관심상품"],
    ["보고서 / 내보내기", "tool:보고서 / 내보내기"],
    ["데이터 상태", "/status"],
    ["사용자 설정", "tool:설정"],
  ],
] as [string, string][];
function nextEventKst(event: any): string {
  if (!event?.scheduled_at) return `${event?.display_date ?? "—"} · 시간 미정`;
  return new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(event.scheduled_at));
}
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
    [palette, setPalette] = useState(false),
    [query, setQuery] = useState(""),
    [paletteIndex, setPaletteIndex] = useState(0),
    [preferences, setPreferences] = useState<UserPreferences | null>(null);
  useEffect(() => {
    setPreferences(readPreferences());
    const unsubscribe = subscribePreferences(setPreferences);
    const load = () =>
      void api.resource("/api/v1/dashboard/topbar").then((r) => {
        if (r.ok) {
          setData(r.data);
          window.dispatchEvent(new Event("cme-runtime-refresh"));
        }
      });
    load();
    const timer = setInterval(load, 60000);
    const editable = (target: EventTarget | null) =>
      target instanceof HTMLElement &&
      (target.matches("input,textarea,select,[contenteditable=true]") ||
        Boolean(
          target.closest("input,textarea,select,[contenteditable=true]"),
        ));
    const key = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPalette(true);
        return;
      }
      const shortcuts = readPreferences().shortcuts;
      if (editable(event.target) || !shortcuts.enabled) return;
      if (event.key === "/") {
        event.preventDefault();
        setPalette(true);
        return;
      }
      const bindings = shortcuts.bindings;
      const action: Record<string, () => void> = {
        [bindings.macro.toLowerCase()]: () => location.assign("/"),
        [bindings.assets.toLowerCase()]: () => location.assign("/assets"),
        [bindings.calendar.toLowerCase()]: () => location.assign("/calendar"),
        [bindings.watchlist.toLowerCase()]: () => open("관심상품"),
        [bindings.alerts.toLowerCase()]: () => open("알림"),
        [bindings.playbook.toLowerCase()]: () => open("거래 검토서"),
        [bindings.journal.toLowerCase()]: () => open("거래 일지"),
        [bindings.fullscreen.toLowerCase()]: () => {
          const chart = document.querySelector(
            "[data-testid=interactive-chart]",
          ) as HTMLElement | null;
          void chart?.requestFullscreen();
        },
      };
      action[event.key.toLowerCase()]?.();
    };
    const external = (event: Event) =>
      open((event as CustomEvent<string>).detail);
    const eventDetail = (event: Event) => {
      setDrawer("이벤트 상세");
      setDetail((event as CustomEvent<Record<string, unknown>>).detail);
    };
    window.addEventListener("keydown", key);
    window.addEventListener("cme-open-tool", external);
    window.addEventListener("cme-event-detail", eventDetail);
    return () => {
      clearInterval(timer);
      unsubscribe();
      window.removeEventListener("keydown", key);
      window.removeEventListener("cme-open-tool", external);
      window.removeEventListener("cme-event-detail", eventDetail);
    };
  }, []);
  const open = (name: string, path?: string) => {
    setDrawer(name);
    setDetail(null);
    if (path)
      void api
        .resource(path)
        .then((r) => setDetail(r.ok ? r.data : { 상태: "분석 API 연결 실패" }));
  };
  const run = (target: string) => {
    setPalette(false);
    setQuery("");
    setPaletteIndex(0);
    if (target.startsWith("tool:")) open(target.slice(5));
    else location.assign(target);
  };
  const commands = COMMANDS.filter(([label]) =>
    label.toLowerCase().includes(query.toLowerCase()),
  ).slice(0, 12);
  const unread = preferences?.alerts.history.filter((x) => !x.read).length ?? 0;
  const ToolComponent = TOOL_COMPONENTS[drawer];
  return (
    <div className="terminal-shell">
      <AlertRuntime />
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
                  ? `${d.actual_contract ? "실제 계약" : "보조 연속선물"}: ${num(d.value)}`
                  : num(d.value)}
              </span>
              <small>{ko(d.freshness_status)}</small>
            </div>
          ))}
        </div>
        <div className="system-pills">
          <span>
            운영 레짐 <b>{ko(data?.regime?.final_regime)}</b>
          </span>
          <span>
            위험 오버레이 <b>{ko(data?.regime?.risk_overlay)}</b>
          </span>
          <span>
            다음 주요 이벤트{" "}
            <b>
              {data?.next_verified_event
                ? `${data.next_verified_event.title_ko} · ${nextEventKst(data.next_verified_event)} KST`
                : "확인된 미래 주요 일정 없음 · 범위 확인 필요"}
            </b>
          </span>
          <Link href="/status">
            데이터 상태: 부분 연결
            <small>
              {["market", "fred", "eia", "cftc", "sec", "universe"]
                .map(
                  (id) =>
                    `${id.toUpperCase()} ${data?.provider_summary?.find((p: any) => p.provider_id === id)?.operational ? "✓" : "△"}`,
                )
                .join(" · ")}{" "}
              · 캘린더 자동 ✓ · 실제 CME 계약/옵션은 권한 필요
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
          ["검색 Ctrl+K", ""],
          [`알림${unread ? ` ${unread}` : ""}`, ""],
          ["포트폴리오", ""],
          ["거래 검토서", ""],
          ["관심상품", ""],
          ["설정", ""],
        ].map(([name, path]) => (
          <button
            key={name}
            onClick={() =>
              name.startsWith("검색")
                ? setPalette(true)
                : open(name.startsWith("알림") ? "알림" : name, path)
            }
          >
            {name}
          </button>
        ))}
      </nav>
      <main>{children}</main>
      <footer>
        자동 보조 시장·공식 데이터는 최신화 · 실제 CME 계약·옵션은 권한 공급자 연결 전 보조값과 엄격히 분리 · 한국 표준시
      </footer>
      {drawer && (
        <aside
          className="event-drawer workstation-drawer"
          aria-label={`${drawer} 보조 도구`}
        >
          <button onClick={() => setDrawer("")}>닫기</button>
          <h2>{drawer}</h2>
          {ToolComponent ? (
            <ToolComponent />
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
      {palette && (
        <div
          className="command-backdrop"
          role="presentation"
          onMouseDown={() => setPalette(false)}
        >
          <section
            className="command-palette"
            role="dialog"
            aria-modal="true"
            aria-label="전역 검색"
            onMouseDown={(e) => e.stopPropagation()}
          >
            <input
              autoFocus
              aria-label="전역 검색어"
              placeholder="상품, 매크로, 이벤트, 도구 검색"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setPaletteIndex(0);
              }}
              onKeyDown={(e) => {
                if (e.key === "Escape") setPalette(false);
                if (e.key === "ArrowDown") {
                  e.preventDefault();
                  setPaletteIndex((index) =>
                    Math.min(index + 1, Math.max(0, commands.length - 1)),
                  );
                }
                if (e.key === "ArrowUp") {
                  e.preventDefault();
                  setPaletteIndex((index) => Math.max(index - 1, 0));
                }
                if (e.key === "Enter" && commands[paletteIndex])
                  run(commands[paletteIndex][1]);
              }}
            />
            <div role="listbox">
              {commands.map(([label, target], i) => (
                <button
                  role="option"
                  aria-selected={i === paletteIndex}
                  key={`${label}-${target}`}
                  onClick={() => run(target)}
                  onMouseEnter={() => setPaletteIndex(i)}
                >
                  {label}
                  <small>
                    {target.startsWith("tool:") ? "보조 도구" : "작업공간 이동"}
                  </small>
                </button>
              ))}
            </div>
            <small>
              ↑↓ 탐색 · Enter 열기 · Esc 닫기 · 입력 중 숫자/도구 단축키 비활성
            </small>
          </section>
        </div>
      )}
    </div>
  );
}
