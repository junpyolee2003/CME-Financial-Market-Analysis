"use client";
import { useEffect, useMemo, useState } from "react";
import { api, API_BASE_URL } from "@/lib/api";
import { InteractiveChart, type ChartBar } from "./interactive-chart";

type SourceId = "binance_proxy" | "massive" | "yahoo_aux" | "research_history";
const EMPTY_EVENTS: { time: string; title: string }[] = [];

function upsertBar(rows: ChartBar[], next: ChartBar): ChartBar[] {
  if (!rows.length) return [next];
  const last = rows[rows.length - 1];
  if (last.event_time === next.event_time) return [...rows.slice(0, -1), next];
  if (Date.parse(next.event_time) > Date.parse(last.event_time))
    return [...rows, next].slice(-1500);
  const index = rows.findIndex((row) => row.event_time === next.event_time);
  if (index < 0) return rows;
  const copy = [...rows];
  copy[index] = next;
  return copy;
}

export function LiveMarketChart({
  asset,
  events = EMPTY_EVENTS,
  system,
  syncGroup,
  syncCrosshair = false,
}: {
  asset: string;
  events?: { time: string; title: string }[];
  system?: any;
  syncGroup?: string;
  syncCrosshair?: boolean;
}) {
  const [sourceId, setSourceId] = useState<SourceId>("binance_proxy");
  const [interval, setInterval] = useState("5m");
  const [bars, setBars] = useState<ChartBar[]>([]);
  const [liveBar, setLiveBar] = useState<ChartBar | null>(null);
  const [meta, setMeta] = useState<any>(null);
  const [catalog, setCatalog] = useState<any[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    void api.marketSources(asset).then((result) => {
      if (active && result.ok) setCatalog((result.data as any).sources ?? []);
    });
    return () => { active = false; };
  }, [asset]);

  useEffect(() => {
    let active = true;
    setBars([]);
    setLiveBar(null);
    setMeta(null);
    setError("");
    const load = async () => {
      const result =
        sourceId === "yahoo_aux"
          ? await api.chart(`${asset}_AUTO_AUX`, interval)
          : sourceId === "research_history"
            ? await api.chart(`${asset}_CONTINUOUS_RESEARCH`, interval)
            : await api.marketBars(asset, sourceId, interval, 1000);
      if (!active) return;
      if (!result.ok) {
        setError("시장 데이터 연결 실패 · 공급자 상태를 확인하세요.");
        return;
      }
      const data = result.data as any;
      if (data.status === "UNAVAILABLE") {
        setError(data.message_ko ?? "선택한 시장 데이터 공급자를 사용할 수 없습니다.");
        setBars([]);
        setMeta(data);
        return;
      }
      setBars((data.bars ?? []) as ChartBar[]);
      setMeta(data);
      setError("");
    };
    void load();
    const timer = window.setInterval(
      load,
      sourceId === "massive"
        ? 300_000
        : sourceId === "research_history"
          ? 3_600_000
          : 60_000,
    );
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [asset, sourceId, interval]);

  useEffect(() => {
    if (sourceId !== "binance_proxy") return;
    let active = true;
    let socket: WebSocket | null = null;
    let retry: number | undefined;
    const base = API_BASE_URL.replace(/^http:/, "ws:").replace(/^https:/, "wss:");
    const connect = () => {
      if (!active) return;
      socket = new WebSocket(
        `${base}/api/v1/market-data/${encodeURIComponent(asset)}/live?interval=${encodeURIComponent(interval)}`,
      );
      socket.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data);
          if (message.type === "bar" && message.bar) {
            const next = message.bar as ChartBar;
            setLiveBar((prior) => {
              if (prior && prior.event_time !== next.event_time)
                setBars((rows) => upsertBar(rows, prior));
              return next;
            });
            setMeta((prior: any) => ({
              ...(prior ?? {}), ...message, status: "OK", freshness_status: "LIVE_PROXY",
            }));
            setError("");
          } else if (message.type === "error") {
            setError(message.message_ko ?? "실시간 Proxy 스트림 오류");
          }
        } catch {}
      };
      socket.onerror = () => { if (active) setError("실시간 Proxy 스트림 재연결 중"); };
      socket.onclose = () => {
        if (active) retry = window.setTimeout(connect, 2000);
      };
    };
    connect();
    return () => {
      active = false;
      if (retry !== undefined) window.clearTimeout(retry);
      socket?.close();
    };
  }, [asset, sourceId, interval]);

  const sourceInfo = useMemo(
    () => catalog.find((item) => item.id === sourceId),
    [catalog, sourceId],
  );
  const sourceText =
    sourceId === "binance_proxy"
      ? `Binance TradFi ${meta?.symbol ?? sourceInfo?.symbol ?? ""} · 실시간 Proxy · CME 계약가격 아님 · Proxy 거래량`
      : sourceId === "massive"
        ? `Massive Futures ${meta?.contract ?? ""} · 실제 CME 계열 계약 · 지연 ${meta?.declared_delay_seconds ?? sourceInfo?.declared_delay_seconds ?? "?"}초`
        : sourceId === "research_history"
          ? "Yahoo 동결 장기 연구 연속선물 · 이전 차트 데이터 · 현재 자동자료 아님"
          : "Yahoo 자동 보조 연속선물 · 공급자 최대 일봉 이력 · 실제 CME 계약/실시간 시세 아님";

  return (
    <div className="live-market-chart">
      <div className="chart-toolbar">
        <label>
          차트 데이터{" "}
          <select
            aria-label="차트 데이터 출처"
            value={sourceId}
            onChange={(event) => {
              const next = event.target.value as SourceId;
              setSourceId(next);
              if (
                ["yahoo_aux", "research_history"].includes(next) &&
                !["1D", "1W"].includes(interval)
              )
                setInterval("1D");
            }}
          >
            <option value="binance_proxy">실시간 Proxy · Binance TradFi</option>
            <option
              value="massive"
              disabled={catalog.find((x) => x.id === "massive")?.configured === false}
            >
              실제 CME 계약 · Massive 지연
            </option>
            <option value="yahoo_aux">현재 보조 연속선물 · Yahoo 최대 이력</option>
            <option value="research_history">이전 장기 연구 차트 · Yahoo 동결</option>
          </select>
        </label>
        <span>{meta?.freshness_status ?? sourceInfo?.label_ko ?? "공급자 확인 중"}</span>
      </div>
      {error && <p className="warning">{error}</p>}
      <InteractiveChart
        bars={bars}
        liveBar={liveBar}
        events={events}
        system={system}
        datasetId={`${asset}_${sourceId.toUpperCase()}`}
        source={sourceText}
        interval={interval}
        onInterval={(next) => {
          if (
            ["yahoo_aux", "research_history"].includes(sourceId) &&
            !["1D", "1W"].includes(next)
          )
            return;
          setInterval(next);
        }}
        syncGroup={syncGroup}
        syncCrosshair={syncCrosshair}
      />
    </div>
  );
}
