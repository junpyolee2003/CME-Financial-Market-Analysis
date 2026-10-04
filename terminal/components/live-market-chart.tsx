"use client";
import { useEffect, useState } from "react";
import { api, API_BASE_URL } from "@/lib/api";
import { InteractiveChart, type ChartBar } from "./interactive-chart";

const EMPTY_EVENTS: { time: string; title: string }[] = [];
const LONG_INTERVALS = new Set(["1D", "1W"]);

function upsertBar(rows: ChartBar[], next: ChartBar): ChartBar[] {
  if (!rows.length) return [next];
  const last = rows[rows.length - 1];
  if (last.event_time === next.event_time) return [...rows.slice(0, -1), next];
  if (Date.parse(next.event_time) > Date.parse(last.event_time))
    return [...rows, next];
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
  // Canonical asset chart opens on the full Yahoo continuous-futures history.
  // Intraday timeframes are a separate realtime proxy view because their price
  // scale cannot be safely stitched onto Yahoo/CME continuous futures.
  const [interval, setInterval] = useState("1D");
  const [bars, setBars] = useState<ChartBar[]>([]);
  const [liveBar, setLiveBar] = useState<ChartBar | null>(null);
  const [meta, setMeta] = useState<any>(null);
  const [error, setError] = useState("");

  const longHistory = LONG_INTERVALS.has(interval);

  useEffect(() => {
    let active = true;
    setBars([]);
    setLiveBar(null);
    setMeta(null);
    setError("");

    const load = async () => {
      const result = longHistory
        ? await api.chart(`${asset}_AUTO_AUX`, interval)
        : await api.marketBars(asset, "binance_proxy", interval, 1500, true);

      if (!active) return;
      if (!result.ok) {
        setError("시장 데이터 연결 실패 · 공급자 상태를 확인하세요.");
        return;
      }

      const data = result.data as any;
      if (data.status === "UNAVAILABLE") {
        setError(data.message_ko ?? "선택한 시간봉 데이터를 사용할 수 없습니다.");
        setBars([]);
        setMeta(data);
        return;
      }

      setBars((data.bars ?? []) as ChartBar[]);
      setMeta(data);
      setError("");
    };

    void load();
    const timer = longHistory ? window.setInterval(load, 900_000) : undefined;
    return () => {
      active = false;
      if (timer !== undefined) window.clearInterval(timer);
    };
  }, [asset, interval, longHistory]);

  useEffect(() => {
    if (longHistory) return;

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
              ...(prior ?? {}),
              ...message,
              status: "OK",
              freshness_status: "LIVE_PROXY",
            }));
            setError("");
          } else if (message.type === "error") {
            setError(message.message_ko ?? "실시간 Proxy 스트림 오류");
          }
        } catch {}
      };
      socket.onerror = () => {
        if (active) setError("실시간 Proxy 스트림 재연결 중");
      };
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
  }, [asset, interval, longHistory]);

  const sourceText = longHistory
    ? `Yahoo Finance ${asset}=F · 연속선물 공급자 최대 이력 · 장기 분석 기준 · 실제 선택 CME 계약 아님`
    : `Binance TradFi ${meta?.symbol ?? ""} · 상장 이후 공급자 최대 과거 이력 + 실시간 Proxy · Yahoo/CME 장기 가격축과 합성하지 않음 · CME 계약가격 아님`;

  return (
    <div className="live-market-chart">
      <div className="chart-toolbar">
        <span>
          {longHistory
            ? "장기 차트 기준 · Yahoo 연속선물 최대 이력"
            : "장중 차트 · Binance TradFi 상장 이후 최대 이력 + 실시간 Proxy"}
        </span>
        <span>
          {longHistory
            ? "1D/1W 분석·지표는 동일한 Yahoo 최대 이력 데이터 사용"
            : "1m~4h는 Proxy 상장 이후 최대 이력을 사용하며, 장기 Yahoo 시계열과는 동일 자산 분석 안에서 결합하되 가격축 자체는 합성하지 않음"}
        </span>
      </div>

      {error && <p className="warning">{error}</p>}

      <InteractiveChart
        bars={bars}
        liveBar={longHistory ? null : liveBar}
        events={events}
        system={longHistory ? system : undefined}
        datasetId={
          longHistory
            ? `${asset}_YAHOO_MAX_HISTORY`
            : `${asset}_BINANCE_INTRADAY_PROXY`
        }
        source={sourceText}
        interval={interval}
        onInterval={setInterval}
        syncGroup={syncGroup}
        syncCrosshair={syncCrosshair}
      />
    </div>
  );
}
