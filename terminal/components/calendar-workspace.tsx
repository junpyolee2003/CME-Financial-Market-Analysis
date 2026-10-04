"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ko } from "@/lib/presentation";
import { Evidence, Badge } from "./evidence";
import { ExportBar } from "./workstation-tools";
import {
  readPreferences,
  subscribePreferences,
  updatePreferences,
} from "@/lib/preferences";
const CATEGORIES = [
  "ECONOMIC",
  "MONETARY_POLICY",
  "EARNINGS",
  "ENERGY",
  "POSITIONING",
  "FUTURES_OPTIONS",
  "POLITICAL_FISCAL_POLICY",
  "GEOPOLITICAL",
];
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
export function eventClock(e: any) {
  if (e.scheduled_time_kst)
    return new Intl.DateTimeFormat("ko-KR", {
      timeZone: "Asia/Seoul",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).format(new Date(e.scheduled_time_kst));
  if (e.time_precision === "BMO") return "장전";
  if (e.time_precision === "AMC") return "장후";
  if (e.time_precision === "DURING_SESSION") return "장중";
  return "";
}
export function eventTime(e: any) {
  return e.scheduled_time_kst
    ? new Intl.DateTimeFormat("ko-KR", {
        timeZone: "Asia/Seoul",
        dateStyle: "short",
        timeStyle: "short",
      }).format(new Date(e.scheduled_time_kst))
    : `${e.display_date} · ${ko(e.time_precision ?? "TIME_UNKNOWN")}`;
}
export function CalendarWorkspace() {
  const [data, setData] = useState<any>(null),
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
    [view, setView] = useState("월간"),
    [days, setDays] = useState(7),
    [error, setError] = useState(""),
    [favorites, setFavorites] = useState<string[]>([]);
  useEffect(() => {
    const load = () =>
      void api.calendar().then((r) => {
        if (r.ok) {
          setData(r.data);
          setError("");
        } else setError("캘린더 API 연결 실패 · 소스 상태 확인 필요");
      });
    load();
    const timer = setInterval(load, 60000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    setFavorites(readPreferences().favoriteEvents);
    return subscribePreferences((preferences) =>
      setFavorites(preferences.favoriteEvents),
    );
  }, []);
  const toggleFavorite = (eventId: string) =>
    updatePreferences((preferences) => {
      preferences.favoriteEvents = favorites.includes(eventId)
        ? favorites.filter((item) => item !== eventId)
        : [...favorites, eventId];
    });
  const events: any[] = data?.events ?? [];
  const matches = (e: any) =>
    (!category || e.event_type === category) &&
    (!asset || e.affected_assets.includes(asset)) &&
    (!importance || e.importance === importance) &&
    (!verification || e.verification_status === verification);
  const visible = events.filter(matches),
    rail = (data?.[`upcoming_${days}_days`] ?? []).filter(matches);
  const move = (delta: number) => {
    const [y, m] = month.split("-").map(Number);
    setMonth(new Date(Date.UTC(y, m - 1 + delta, 1)).toISOString().slice(0, 7));
  };
  const dayEvents = events.filter((e) => e.display_date === selected);
  return (
    <div className="workspace calendar-workspace">
      <header className="page-heading">
        <div>
          <h1>이벤트 캘린더</h1>
          <p>공식 확정 일정 + 공급자 예상 실적 일정 + 역사 발표 · KST</p>
          <p className="warning">
            자동 재검증 1시간 · 화면 60초 자동 갱신 · 일정 변경/시간 확정/공식 취소를 최신 소스에서 반영
          </p>
          <p className="warning">
            실적 예상일은 '예상'으로 구분하며 공식 IR 확정 시 자동 승격됩니다. 빈 날짜는 이벤트 부재를 뜻하지 않습니다.
          </p>
        </div>
      </header>
      {error && <p role="alert">{error}</p>}
      <details className="panel coverage-panel">
        <summary>일정 종류별 확인 범위 · 전체 합의 분류</summary>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>분류</th>
                <th>세부 일정</th>
                <th>확인 범위</th>
                <th>출처</th>
              </tr>
            </thead>
            <tbody>
              {(data?.taxonomy_coverage ?? []).map((c: any) => (
                <tr key={c.event_subtype}>
                  <td>{ko(c.event_type)}</td>
                  <td title={c.event_subtype}>{c.label_ko}</td>
                  <td>
                    <Badge value={c.coverage_status} />
                    {!c.verified_subtype_events_present && (
                      <small>이 세부 유형의 검증된 일정 확인 필요</small>
                    )}
                  </td>
                  <td>
                    {c.source_ids
                      .map(
                        (id: string) =>
                          data.source_statuses.find(
                            (s: any) => s.source_id === id,
                          )?.provider ?? ko(id),
                      )
                      .join(" / ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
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
          <button
            key={v}
            className={view === v ? "active" : ""}
            onClick={() => setView(v)}
          >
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
          {CATEGORIES.map((k) => (
            <option key={k} value={k}>
              {ko(k)}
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
          {["HIGH", "MEDIUM", "LOW"].map((v) => (
            <option key={v} value={v}>
              {ko(v)}
            </option>
          ))}
        </select>
        <select
          aria-label="검증 상태"
          value={verification}
          onChange={(e) => setVerification(e.target.value)}
        >
          <option value="">전체 검증 상태</option>
          {[
            "VERIFIED_FUTURE_SCHEDULE",
            "DATE_ONLY_VERIFIED",
            "VERIFIED_HISTORICAL_RELEASE",
          ].map((v) => (
            <option key={v} value={v}>
              {ko(v)}
            </option>
          ))}
        </select>
      </div>
      <div className="calendar-layout">
        <section className="panel calendar-main" data-testid="calendar-shell">
          {view === "월간" ? (
            <>
              <div className="month-grid weekdays">
                {"일월화수목금토".split("").map((d) => (
                  <b key={d}>{d}</b>
                ))}
              </div>
              <div className="month-grid">
                {monthCells(month).map((day, i) => {
                  const es = visible
                    .filter((e) => e.display_date === day)
                    .sort(
                      (a, b) =>
                        Number(b.importance === "HIGH") -
                        Number(a.importance === "HIGH"),
                    );
                  return day ? (
                    <button
                      className="calendar-day"
                      key={day}
                      aria-label={`${day} ${es.length}건`}
                      onClick={() => setSelected(day)}
                    >
                      <b>{Number(day.slice(-2))}</b>
                      <small>{es.length}건</small>
                      {es.slice(0, 3).map((e) => (
                        <span
                          key={e.event_id}
                          className={`category-${e.event_type}`}
                          title={`${ko(e.event_type)} · ${eventTime(e)}`}
                        >
                          {e.status === "CANCELLED"
                            ? "취소 · "
                            : e.status === "POSTPONED"
                              ? "연기 · "
                              : ""}
                          {e.verification_status === "PROVIDER_ESTIMATED_SCHEDULE" ||
                          e.verification_status === "MULTI_PROVIDER_ESTIMATED_SCHEDULE"
                            ? "예상 · "
                            : ""}
                          {eventClock(e) ? `${eventClock(e)} · ` : ""}
                          {e.title_ko}
                        </span>
                      ))}
                      {es.length > 3 && <strong>+{es.length - 3}</strong>}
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
                  {eventTime(e)} · {e.title_ko}
                </button>
              ))
          )}
          {!visible.some((e) => e.display_date.startsWith(month)) && (
            <p>확인된 이벤트 없음 · 미래 일정 소스 범위 불완전</p>
          )}
          <small>
            날짜 클릭: 필터와 무관하게 해당 날짜의 모든 확인된 이벤트
          </small>
        </section>
        <aside className="panel upcoming-rail">
          <h2>예정 이벤트</h2>
          <div className="chart-toolbar">
            {[7, 30].map((n) => (
              <button
                className={days === n ? "active" : ""}
                key={n}
                onClick={() => setDays(n)}
              >
                다음 {n}일
              </button>
            ))}
          </div>
          <p>중요도 높음 우선 · KST</p>
          {rail.map((e: any) => (
            <button
              className="event-card"
              key={e.event_id}
              onClick={() => setSelected(e.display_date)}
            >
              <b>
                {e.verification_status === "PROVIDER_ESTIMATED_SCHEDULE" ||
                e.verification_status === "MULTI_PROVIDER_ESTIMATED_SCHEDULE"
                  ? "예상 · "
                  : ""}
                {e.title_ko}
              </b>
              <small>{eventTime(e)}</small>
              <small>
                {ko(e.event_type)} · {e.affected_assets.join(" / ")}
              </small>
              <Badge value={e.verification_status} />
              <small>
                {e.source} · {ko(e.freshness_status)}
              </small>
            </button>
          ))}
          {!rail.length && (
            <p>이 기간 확인된 이벤트 없음 · 소스 범위 확인 필요</p>
          )}
        </aside>
      </div>
      <details className="panel">
        <summary>공식 소스별 연결·갱신 상태</summary>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>공식 소스</th>
                <th>접근 / 파서</th>
                <th>미래 건수 / 최근 일정</th>
                <th>마지막 성공</th>
                <th>다음 확인</th>
                <th>세부 유형</th>
                <th>안내</th>
              </tr>
            </thead>
            <tbody>
              {(data?.source_statuses ?? []).map((s: any) => (
                <tr key={s.source_id}>
                  <td>
                    {s.source_url ? (
                      <a href={s.source_url} target="_blank" rel="noreferrer">
                        {s.provider}
                      </a>
                    ) : (
                      s.provider
                    )}
                  </td>
                  <td>
                    <Badge value={s.status} />
                    <small>{ko(s.access_status)} / {ko(s.parser_status)}</small>
                  </td>
                  <td>{s.future_event_count ?? s.event_count ?? 0}<small>{s.nearest_verified_future_event ?? "검증 미래 일정 없음"}</small></td>
                  <td>{s.last_successful_update ?? "성공 기록 없음"}</td>
                  <td>{s.next_retry_at ?? "예정 확인 필요"}</td>
                  <td>{s.affected_event_subtypes?.join(" / ") || "확인된 세부 유형 없음"}</td>
                  <td>
                    {s.safe_error_reason ?? s.error_message_safe ?? "확인된 일정만 제공"}
                    <small>{ko(s.freshness_status)}</small>
                    <small>
                      새 일정 {s.new_schedule_event_count ?? 0} · 변경 {s.schedule_revision_count ?? 0} ·
                      최신 소스 누락 {s.removed_from_latest_source_count ?? 0}
                    </small>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      {selected && (
        <aside className="event-drawer" data-testid="event-detail">
          <button onClick={() => setSelected("")}>닫기</button>
          <h2>
            {selected} · {dayEvents.length}건
          </h2>
          {CATEGORIES.map((k) => (
            <section key={k}>
              <h3>{ko(k)}</h3>
              {dayEvents
                .filter((e) => e.event_type === k)
                .map((e) => (
                  <article className="panel" key={e.event_id}>
                    <h4>
                      {e.title_ko}{" "}
                      <button
                        className="favorite-star"
                        aria-label={`${e.title_ko} 즐겨찾기`}
                        onClick={() => toggleFavorite(e.event_id)}
                      >
                        {favorites.includes(e.event_id) ? "★" : "☆"}
                      </button>
                    </h4>
                    <p>
                      {eventTime(e)} · 원본 시간대{" "}
                      {e.source_timezone ?? "미확인"}
                    </p>
                    <p>
                      이전 {e.prior ?? "—"} · 컨센서스{" "}
                      {e.consensus ?? "공급자 없음"} · 실제 {e.actual ?? "—"} ·
                      수정 {e.revised ?? "—"} · 예상 대비 {e.surprise ?? "—"}
                    </p>
                    <Badge value={e.verification_status} />
                    <p>
                      일정 상태 {ko(e.status)} · 변경 감지 {ko(e.schedule_change ?? "UNCHANGED")}
                    </p>
                    <p>{e.transmission}</p>
                    {e.source_url && (
                      <a href={e.source_url} target="_blank" rel="noreferrer">
                        출처: {e.source}
                      </a>
                    )}
                    <Evidence
                      value={{
                        stage: e.stage,
                        affected_assets: e.affected_assets,
                        historical_evidence: e.historical_evidence,
                        part6_model_eligibility: e.part6_model_eligibility,
                        chart_marker_status: e.chart_marker_status,
                        scenario_model_impact_status:
                          e.scenario_model_impact_status,
                        announced_at: e.announced_at,
                        available_at: e.available_at,
                        effective_at: e.effective_at,
                        result_available_at: e.result_available_at,
                      }}
                    />
                    <details>
                      <summary>원본 식별자·전체 근거</summary>
                      <Evidence value={e} />
                    </details>
                  </article>
                ))}
              {!dayEvents.some((e) => e.event_type === k) && (
                <p>
                  확인된 이벤트 없음 · 세부 종류의 소스 범위는 상단에서 확인
                </p>
              )}
            </section>
          ))}
          <ExportBar
            name={`calendar-${selected}`}
            payload={{
              asOf: new Date().toISOString(),
              date: selected,
              events: dayEvents,
              sourceRole: "VERIFIED_CALENDAR_WITH_EXPLICIT_COVERAGE_STATUS",
            }}
            rows={dayEvents}
          />
        </aside>
      )}
    </div>
  );
}
