"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Evidence } from "./evidence";
const CATEGORIES: Record<string, string> = {
  ECONOMIC: "경제지표",
  MONETARY_POLICY: "통화정책",
  EARNINGS: "기업실적",
  ENERGY: "에너지",
  POSITIONING: "포지셔닝",
  FUTURES_OPTIONS: "선물/옵션 시장 구조",
  POLITICAL_FISCAL_POLICY: "정치·재정·정책",
  GEOPOLITICAL: "지정학/기타",
};
export function monthCells(month: string) {
  const [year, m] = month.split("-").map(Number);
  const start = new Date(Date.UTC(year, m - 1, 1)).getUTCDay(),
    days = new Date(Date.UTC(year, m, 0)).getUTCDate();
  return Array.from({ length: Math.ceil((start + days) / 7) * 7 }, (_, i) =>
    i >= start && i < start + days
      ? `${month}-${String(i - start + 1).padStart(2, "0")}`
      : null,
  );
}
export function CalendarWorkspace() {
  const [events, setEvents] = useState<any[]>([]),
    [month, setMonth] = useState(
      new Intl.DateTimeFormat("sv-SE", {
        timeZone: "Asia/Seoul",
        year: "numeric",
        month: "2-digit",
      }).format(new Date()),
    ),
    [category, setCategory] = useState(""),
    [asset, setAsset] = useState(""),
    [importance, setImportance] = useState(""),
    [verification, setVerification] = useState(""),
    [selected, setSelected] = useState(""),
    [view, setView] = useState("월간");
  useEffect(() => {
    void api.calendar().then((r) => {
      if (r.ok) setEvents((r.data as any).events);
    });
  }, []);
  const visible = events.filter(
    (e) =>
      (!category || e.event_type === category) &&
      (!asset || e.affected_assets.includes(asset)) &&
      (!importance || e.importance === importance) &&
      (!verification || e.verification_status === verification),
  );
  const move = (delta: number) => {
    const [y, m] = month.split("-").map(Number);
    setMonth(new Date(Date.UTC(y, m - 1 + delta, 1)).toISOString().slice(0, 7));
  };
  const dayEvents = events.filter((e) => e.display_date === selected);
  return (
    <div className="workspace">
      <header className="page-heading">
        <div>
          <h1>이벤트 캘린더</h1>
          <p>
            미래 이벤트 확인 불완전 · 컨센서스 공급자 없음 · 날짜만 확인된
            일정은 시간을 추정하지 않습니다.
          </p>
        </div>
      </header>
      <div className="calendar-controls">
        <button onClick={() => move(-1)}>이전 달</button>
        <input
          aria-label="월 선택"
          type="month"
          value={month}
          onChange={(e) => setMonth(e.target.value)}
        />
        <button onClick={() => move(1)}>다음 달</button>
        {["월간", "리스트"].map((v) => (
          <button key={v} onClick={() => setView(v)}>
            {v}
          </button>
        ))}
      </div>
      <div className="event-filters">
        <select
          aria-label="이벤트 종류"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
        >
          <option value="">전체 종류</option>
          {Object.entries(CATEGORIES).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <select
          aria-label="자산"
          value={asset}
          onChange={(e) => setAsset(e.target.value)}
        >
          <option value="">전체 자산</option>
          {["NQ", "GC", "SI", "CL", "NG"].map((a) => (
            <option key={a}>{a}</option>
          ))}
        </select>
        <select
          aria-label="중요도"
          value={importance}
          onChange={(e) => setImportance(e.target.value)}
        >
          <option value="">전체 중요도</option>
          <option value="HIGH">높음</option>
          <option value="MEDIUM">보통</option>
          <option value="LOW">낮음</option>
        </select>
        <select
          aria-label="검증 상태"
          value={verification}
          onChange={(e) => setVerification(e.target.value)}
        >
          <option value="">전체 검증 상태</option>
          {[...new Set(events.map((e) => e.verification_status))].map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
      </div>
      <section className="panel" data-testid="calendar-shell">
        {view === "월간" ? (
          <>
            <div className="month-grid weekdays">
              {"일월화수목금토".split("").map((d) => (
                <b key={d}>{d}</b>
              ))}
            </div>
            <div className="month-grid">
              {monthCells(month).map((day, i) => {
                const es = visible.filter((e) => e.display_date === day);
                return day ? (
                  <button
                    className="calendar-day"
                    key={day}
                    onClick={() => setSelected(day)}
                  >
                    <b>{Number(day.slice(-2))}</b>
                    <small>{es.length}건</small>
                    {es.slice(0, 3).map((e) => (
                      <span
                        key={e.event_id}
                        className={`category-${e.event_type}`}
                      >
                        {CATEGORIES[e.event_type]} · {e.title_ko}
                      </span>
                    ))}
                  </button>
                ) : (
                  <div className="calendar-day empty" key={i} />
                );
              })}
            </div>
          </>
        ) : (
          visible
            .filter((e) => e.display_date.startsWith(month))
            .map((e) => (
              <button
                className="event-card"
                key={e.event_id}
                onClick={() => setSelected(e.display_date)}
              >
                {e.display_date} · {e.title_ko}
              </button>
            ))
        )}
        <p>
          날짜 클릭: 필터와 무관하게 해당 날짜의 모든 이벤트 표시 · 확인되지
          않은 미래 일정은 추가하지 않습니다.
        </p>
      </section>
      {selected && (
        <aside className="event-drawer" data-testid="event-detail">
          <button onClick={() => setSelected("")}>닫기</button>
          <h2>
            {selected} · {dayEvents.length}건
          </h2>
          {Object.entries(CATEGORIES).map(([k, label]) => (
            <section key={k}>
              <h3>{label}</h3>
              {dayEvents
                .filter((e) => e.event_type === k)
                .map((e) => (
                  <article className="panel" key={e.event_id}>
                    <h4>{e.title_ko}</h4>
                    <p>
                      KST {e.scheduled_time_kst ?? "시간 미확정"} · 원본{" "}
                      {e.source_timezone}
                    </p>
                    <p>
                      컨센서스 {e.consensus ?? "공급자 없음"} · 실제{" "}
                      {e.actual ?? "—"} · 이전 {e.prior ?? "—"} · 수정{" "}
                      {e.revised ?? "—"}
                    </p>
                    <Evidence value={e} />
                  </article>
                ))}
              {!dayEvents.some((e) => e.event_type === k) && (
                <p>확인된 이벤트 없음</p>
              )}
            </section>
          ))}
        </aside>
      )}
    </div>
  );
}
