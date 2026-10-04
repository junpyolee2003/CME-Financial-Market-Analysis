"use client";
import { useEffect, useState } from "react";
import { api, API_BASE_URL } from "@/lib/api";
import { InteractiveChart, type ChartBar } from "./interactive-chart";

const EMPTY_EVENTS: { time: string; title: string }[] = [];
const YAHOO_INTERVALS = ["1D", "1W"];
const PROXY_INTERVALS = ["1m", "5m", "10m", "15m", "1h", "4h", "1D", "1W"];
type ChartSource = "yahoo" | "binance_proxy";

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
  const [source, setSource] = useState<ChartSource>("yahoo");
  const [interval, setInterval] = useState("1D");
  const [bars, setBars] = useState<ChartBar[]>([]);
  const [liveBar, setLiveBar] = useState<ChartBar | null>(null);
  const [meta, setMeta] = useState<any>(null);
  const [error, setError] = useState("");

  const isYahoo = source === "yahoo";
  const availableIntervals = isYahoo ? YAHOO_INTERVALS : PROXY_INTERVALS;

  useEffect(() => {
    if (isYahoo && !YAHOO_INTERVALS.includes(interval)) setInterval("1D");
  }, [isYahoo, interval]);

  useEffect(() => {
    let active = true;
    setBars([]);
    setLiveBar(null);
    setMeta(null);
    setError("");

    const load = async () => {
      const result = isYahoo
        ? await api.chart(`${asset}_AUTO_AUX`, interval)
        : await api.marketBars(asset, "binance_proxy", interval, 1500, true);

      if (!active) return;
      if (!result.ok) {
        setError("시장 데이터 연결 실패 · 공급자 상태를 확인하세요.");
        return;
      }

      const data = result.data as any;
      if (data.status === "UNAVAILABLE") {
        setError(data.message_ko ?? "선택한 차트 데이터를 사용할 수 없습니다.");
        setBars([]);
        setMeta(data);
        return;
      }

      setBars((data.bars ?? []) as ChartBar[]);
      setMeta(data);
      setError("");
    };

    void load();
    const timer = isYahoo ? window.setInterval(load, 900_000) : undefined;
    return () => {
      active = false;
      if (timer !== undefined) window.clearInterval(timer);
    };
  }, [asset, interval, isYahoo]);

  useEffect(() => {
    if (isYahoo) return;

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
  }, [asset, interval, isYahoo]);

  const sourceText = isYahoo
    ? `Yahoo Finance ${asset}=F · 연속선물 공급자 최대 이력 · 실제 선택 CME 계약 아님`
    : `Binance TradFi ${meta?.symbol ?? ""} · Proxy 상장 이후 공급자 최대 이력 + WebSocket 실시간 · CME 계약가격 아님`;

  return (
    <div className="live-market-chart">
      <div className="chart-toolbar">
        <label>
          차트 데이터{" "}
          <select
            aria-label="차트 데이터 출처"
            value={source}
            onChange={(event) => {
              const next = event.target.value as ChartSource;
              setSource(next);
              if (next === "yahoo" && !YAHOO_INTERVALS.includes(interval))
                setInterval("1D");
            }}
          >
            <option value="yahoo">Yahoo 연속선물 · 최대 이력</option>
            <option value="binance_proxy">
              Binance TradFi Proxy · 최대 이력 + 실시간
            </option>
          </select>
        </label>
        <span>
          {isYahoo
            ? "Yahoo 차트는 Yahoo가 제공하는 최대 과거 이력 전체"
            : `Proxy 차트는 해당 상품 상장 이후 최대 과거 이력 전체 · ${meta?.history_page_count ?? "…"}개 페이지`}
        </span>
      </div>

      {error && <p className="warning">{error}</p>}

      <InteractiveChart
        bars={bars}
        liveBar={isYahoo ? null : liveBar}
        events={events}
        system={isYahoo ? system : undefined}
        datasetId={
          isYahoo
            ? `${asset}_YAHOO_MAX_HISTORY`
            : `${asset}_BINANCE_MAX_HISTORY_PROXY`
        }
        source={sourceText}
        interval={interval}
        availableIntervals={availableIntervals}
        onInterval={setInterval}
        syncGroup={syncGroup}
        syncCrosshair={syncCrosshair}
      />
    </div>
  );
}
