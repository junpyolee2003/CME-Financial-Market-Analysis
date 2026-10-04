"use client";
import { useEffect, useRef, useState } from "react";
import {
  CandlestickSeries,
  ColorType,
  HistogramSeries,
  LineSeries,
  createChart,
  createSeriesMarkers,
  type IChartApi,
  type ISeriesApi,
  type UTCTimestamp,
} from "lightweight-charts";
import { indicators, INDICATORS, type Bar } from "@/lib/indicators";
import {
  DEFAULT_OVERLAYS,
  OVERLAY_STORAGE_KEY,
  parseOverlayPreferences,
  selectAutomaticLevels,
  type OverlayPreferences,
} from "@/lib/chart-preferences";
import {
  readPreferences,
  subscribePreferences,
  updatePreferences,
  type IndicatorSetting,
} from "@/lib/preferences";
export type ChartBar = Bar;
type Anchor = { time: number; price: number };
type Drawing = {
  kind: string;
  anchors: Anchor[];
  text: string;
  source: "USER_GENERATED";
};
const tools: Record<string, string> = {
  trendline: "추세선",
  horizontal_line: "수평선",
  vertical_line: "수직선",
  parallel_channel: "평행 채널",
  fibonacci: "피보나치",
  rectangle: "사각형",
  measurement: "측정",
  text: "주석",
};
const EMPTY_BARS: Bar[] = [];
const EMPTY_EVENTS: { time: string; title: string }[] = [];
export function InteractiveChart({
  bars = EMPTY_BARS,
  scalar = false,
  datasetId = "research",
  interval = "1D",
  onInterval,
  source = "보조 연속선물 · 실제 라이브 아님",
  comparison = EMPTY_BARS,
  events = EMPTY_EVENTS,
  system,
  syncGroup,
  syncCrosshair = false,
  liveBar,
  availableIntervals,
}: {
  bars?: Bar[];
  scalar?: boolean;
  datasetId?: string;
  interval?: string;
  onInterval?: (v: string) => void;
  source?: string;
  comparison?: Bar[];
  events?: { time: string; title: string }[];
  system?: any;
  syncGroup?: string;
  syncCrosshair?: boolean;
  liveBar?: Bar | null;
  availableIntervals?: string[];
}) {
  const host = useRef<HTMLDivElement>(null),
    box = useRef<HTMLDivElement>(null),
    chartRef = useRef<IChartApi | null>(null),
    seriesRef = useRef<ISeriesApi<any> | null>(null),
    volumeRef = useRef<ISeriesApi<any> | null>(null);
  const [mode, setMode] = useState("CANDLE"),
    [indicatorSettings, setIndicatorSettings] = useState<IndicatorSetting[]>(
      [],
    ),
    [tool, setTool] = useState(""),
    [drawings, setDrawings] = useState<Drawing[]>([]),
    [pending, setPending] = useState<Anchor[]>([]),
    [hover, setHover] = useState(""),
    [revision, redraw] = useState(0),
    [annotation, setAnnotation] = useState("주석"),
    [range, setRange] = useState("ALL"),
    [presetName, setPresetName] = useState("");
  const [overlays, setOverlays] = useState<OverlayPreferences>({
    ...DEFAULT_OVERLAYS,
  });
  useEffect(() => {
    try {
      const preferences = readPreferences();
      setOverlays(
        preferences.chart.overlays ??
          parseOverlayPreferences(localStorage.getItem(OVERLAY_STORAGE_KEY)),
      );
      setIndicatorSettings(
        preferences.chart.indicators[`${datasetId}:${interval}`] ?? [],
      );
    } catch {}
    return subscribePreferences((preferences) => {
      setOverlays(preferences.chart.overlays);
      setIndicatorSettings(
        preferences.chart.indicators[`${datasetId}:${interval}`] ?? [],
      );
    });
  }, [datasetId, interval]);
  const changeOverlay = (
    key: keyof OverlayPreferences,
    value: boolean | string,
  ) => {
    setOverlays((prior) => {
      const next = { ...prior, [key]: value } as OverlayPreferences;
      try {
        updatePreferences((p) => {
          p.chart.overlays = next;
        });
      } catch {}
      return next;
    });
  };
  const lastClose = bars.at(-1)?.close;
  const supportLevels = selectAutomaticLevels(
    (system?.structures ?? []) as { price: number }[],
    lastClose,
    overlays.density,
  );
  const fibLevels = selectAutomaticLevels(
    Object.entries(system?.fibonacci ?? {}).flatMap(([label, price]) =>
      label.startsWith("fib_") && typeof price === "number"
        ? [{ label, price }]
        : [],
    ),
    lastClose,
    overlays.density,
  );
  const viewCache = useRef<any>(null);
  const applyingSynchronizedRange = useRef(false);
  const applyingSynchronizedCrosshair = useRef(false);
  const drawingKey = `${datasetId}:${interval}`;
  useEffect(() => {
    try {
      setDrawings(
        (readPreferences().chart.drawings[drawingKey] ?? []) as Drawing[],
      );
    } catch {
      setDrawings([]);
    }
    setPending([]);
  }, [drawingKey]);
  const save = (values: Drawing[]) => {
    setDrawings(values);
    try {
      updatePreferences((p) => {
        p.chart.drawings[drawingKey] = values;
      });
    } catch {}
  };
  useEffect(() => {
    if (!host.current) return;
    const chart = createChart(host.current, {
      height: 430,
      layout: {
        background: { type: ColorType.Solid, color: "#14162b" },
        textColor: "#a5a7c7",
      },
      grid: {
        vertLines: { color: "#242844" },
        horzLines: { color: "#242844" },
      },
      timeScale: { timeVisible: true },
      rightPriceScale: { borderColor: "#353a5b" },
    });
    chartRef.current = chart;
    const main =
      mode === "CANDLE" && !scalar
        ? chart.addSeries(CandlestickSeries, {
            upColor: "#3ee58a",
            downColor: "#ff6b7a",
            wickUpColor: "#3ee58a",
            wickDownColor: "#ff6b7a",
            borderVisible: false,
          })
        : chart.addSeries(LineSeries, { color: "#7478ff" });
    seriesRef.current = main;
    main.setData(
      bars.map((b) => ({
        time: (Date.parse(b.event_time) / 1000) as UTCTimestamp,
        ...(mode === "CANDLE" && !scalar
          ? { open: b.open, high: b.high, low: b.low, close: b.close }
          : { value: b.close }),
      })),
    );
    if (
      overlays.master &&
      overlays.volume &&
      !scalar &&
      bars.some((b) => b.volume !== null)
    ) {
      const v = chart.addSeries(
        HistogramSeries,
        {
          priceFormat: { type: "volume" },
          priceScaleId: "right",
          color: "#7478ff55",
        },
        1,
      );
      volumeRef.current = v;
      v.setData(
        bars
          .filter((b) => b.volume !== null)
          .map((b) => ({
            time: (Date.parse(b.event_time) / 1000) as UTCTimestamp,
            value: b.volume!,
          })),
      );
    }
    if (!scalar) {
      let pane =
        overlays.master &&
        overlays.volume &&
        bars.some((b) => b.volume !== null)
          ? 2
          : 1;
      for (const [indicatorIndex, setting] of indicatorSettings
        .filter((x) => x.enabled)
        .entries()) {
        const overlay = ["SMA", "EMA", "Bollinger"].includes(setting.name);
        const indicatorPane = overlay ? 0 : pane++;
        for (const [i, s] of indicators(
          bars,
          setting.name,
          setting.parameters,
        ).entries()) {
          const histogram = setting.name === "Volume" || s.name === "Histogram";
          const series = chart.addSeries(
            histogram ? HistogramSeries : LineSeries,
            {
              color: ["#f6c85f", "#3ee58a", "#ff6b7a", "#5dbaed", "#925cff"][
                (i + indicatorIndex) % 5
              ],
              priceScaleId: overlay ? "right" : "right",
              ...(histogram
                ? { priceFormat: { type: "volume" as const } }
                : {}),
            },
            indicatorPane,
          );
          series.setData(
            s.values.flatMap((v, j) =>
              v === null || !Number.isFinite(v)
                ? []
                : [
                    {
                      time: (Date.parse(bars[j].event_time) /
                        1000) as UTCTimestamp,
                      value: v,
                      ...(histogram
                        ? {
                            color:
                              s.name === "Histogram"
                                ? v >= 0
                                  ? "#3ee58a88"
                                  : "#ff6b7a88"
                                : bars[j].close >= bars[j].open
                                  ? "#3ee58a66"
                                  : "#ff6b7a66",
                          }
                        : {}),
                    },
                  ],
            ),
          );
        }
      }
    }
    if (comparison.length) {
      const ref = chart.addSeries(LineSeries, {
        color: "#f6c85f",
        priceScaleId: "left",
      });
      ref.setData(
        comparison.map((b) => ({
          time: (Date.parse(b.event_time) / 1000) as UTCTimestamp,
          value: b.close,
        })),
      );
    }
    if (system && !scalar && overlays.master) {
      if (overlays.support)
        for (const level of supportLevels)
          main.createPriceLine({
            price: level.price,
            color: "#7478ff",
            lineWidth: 1,
            lineStyle: 2,
            title: "",
            axisLabelVisible: false,
          });
      if (overlays.fibonacci)
        for (const { price } of fibLevels)
          main.createPriceLine({
            price,
            color: "#925cff",
            lineWidth: 1,
            lineStyle: 3,
            title: "",
            axisLabelVisible: false,
          });
      if (overlays.trend)
        for (const t of system.trendlines ?? [])
          if (t.valid) {
            const line = chart.addSeries(LineSeries, {
              color: "#7478ff",
              lineWidth: 1,
              lastValueVisible: false,
              priceLineVisible: false,
            });
            line.setData([
              {
                time: (Date.parse(t.first_anchor_date) / 1000) as UTCTimestamp,
                value: t.first_anchor_price,
              },
              {
                time: (Date.parse(t.second_anchor_date) / 1000) as UTCTimestamp,
                value: t.second_anchor_price,
              },
            ]);
          }
    }
    const eventDates = new Map(
      events.map((e) => [e.time.slice(0, 10), e.title]),
    );
    const markedDates = new Set<string>();
    const markers = bars.flatMap((b) => {
      const date = b.event_time.slice(0, 10);
      if (!eventDates.has(date) || markedDates.has(date)) return [];
      markedDates.add(date);
      return [{
        time: (Date.parse(b.event_time) / 1000) as UTCTimestamp,
        position: "aboveBar" as const,
        shape: "circle" as const,
        color: "#f6c85f",
        text: undefined,
      }];
    });
    createSeriesMarkers(
      main,
      overlays.master && overlays.events ? markers : [],
    );
    chart.subscribeCrosshairMove((p) => {
      const d = p.seriesData.get(main) as any;
      setHover(d ? `${p.time} · ${d.close ?? d.value}` : "");
      if (syncGroup && syncCrosshair && !applyingSynchronizedCrosshair.current) {
        window.dispatchEvent(
          new CustomEvent(`cme-chart-crosshair:${syncGroup}`, {
            detail: {
              datasetId,
              time: p.time,
              value: d?.close ?? d?.value ?? null,
            },
          }),
        );
      }
    });
    chart.subscribeClick((p) => {
      if (!p.time) return;
      const date =
        typeof p.time === "string"
          ? p.time
          : new Date(Number(p.time) * 1000).toISOString().slice(0, 10);
      const title = eventDates.get(date);
      if (title)
        window.dispatchEvent(
          new CustomEvent("cme-event-detail", { detail: { date, title } }),
        );
    });
    chart.timeScale().subscribeVisibleLogicalRangeChange((visible) => {
      redraw((x) => x + 1);
      if (syncGroup && visible && !applyingSynchronizedRange.current)
        window.dispatchEvent(
          new CustomEvent(`cme-chart-range:${syncGroup}`, {
            detail: { datasetId, visible },
          }),
        );
    });
    const sync = (event: Event) => {
      const detail = (event as CustomEvent<any>).detail;
      if (detail.datasetId !== datasetId && detail.visible) {
        applyingSynchronizedRange.current = true;
        chart.timeScale().setVisibleLogicalRange(detail.visible);
        queueMicrotask(() => {
          applyingSynchronizedRange.current = false;
        });
      }
    };
    const syncCursor = (event: Event) => {
      const detail = (event as CustomEvent<any>).detail;
      if (detail.datasetId === datasetId) return;
      applyingSynchronizedCrosshair.current = true;
      if (detail.time && typeof detail.value === "number")
        chart.setCrosshairPosition(detail.value, detail.time, main);
      else chart.clearCrosshairPosition();
      queueMicrotask(() => {
        applyingSynchronizedCrosshair.current = false;
      });
    };
    if (syncGroup)
      window.addEventListener(`cme-chart-range:${syncGroup}`, sync);
    if (syncGroup && syncCrosshair)
      window.addEventListener(`cme-chart-crosshair:${syncGroup}`, syncCursor);
    chart.timeScale().fitContent();
    if (range !== "ALL" && bars.length) {
      const last = bars.length - 1,
        n = Number(range);
      chart
        .timeScale()
        .setVisibleLogicalRange({ from: Math.max(0, last - n), to: last });
    }
    if (
      viewCache.current?.datasetId === datasetId &&
      viewCache.current?.count === bars.length &&
      viewCache.current?.range === range &&
      viewCache.current?.visible
    )
      chart.timeScale().setVisibleLogicalRange(viewCache.current.visible);
    const observer = new ResizeObserver((entries) => {
      chart.applyOptions({ width: entries[0].contentRect.width });
      redraw((x) => x + 1);
    });
    observer.observe(host.current);
    return () => {
      observer.disconnect();
      viewCache.current = {
        datasetId,
        count: bars.length,
        range,
        visible: chart.timeScale().getVisibleLogicalRange(),
      };
      if (syncGroup)
        window.removeEventListener(`cme-chart-range:${syncGroup}`, sync);
      if (syncGroup && syncCrosshair)
        window.removeEventListener(
          `cme-chart-crosshair:${syncGroup}`,
          syncCursor,
        );
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
      volumeRef.current = null;
    };
  }, [
    bars,
    mode,
    scalar,
    indicatorSettings,
    comparison,
    events,
    range,
    system,
    overlays,
    datasetId,
    syncGroup,
    syncCrosshair,
  ]);
  useEffect(() => {
    if (!liveBar || scalar) return;
    const time = (Date.parse(liveBar.event_time) / 1000) as UTCTimestamp;
    if (mode === "CANDLE")
      seriesRef.current?.update({
        time,
        open: liveBar.open,
        high: liveBar.high,
        low: liveBar.low,
        close: liveBar.close,
      });
    else seriesRef.current?.update({ time, value: liveBar.close });
    if (liveBar.volume !== null)
      volumeRef.current?.update({
        time,
        value: liveBar.volume,
        color:
          liveBar.close >= liveBar.open ? "#3ee58a66" : "#ff6b7a66",
      });
  }, [liveBar, mode, scalar]);

  const persistIndicators = (next: IndicatorSetting[]) => {
    setIndicatorSettings(next);
    updatePreferences((p) => {
      p.chart.indicators[`${datasetId}:${interval}`] = next;
    });
  };
  const toggleIndicator = (name: string) => {
    const existing = indicatorSettings.find((x) => x.name === name);
    persistIndicators(
      existing
        ? indicatorSettings.map((x) =>
            x.name === name ? { ...x, enabled: !x.enabled } : x,
          )
        : [
            ...indicatorSettings,
            {
              id: crypto.randomUUID(),
              name,
              enabled: true,
              parameters: { period: 20 },
            },
          ],
    );
  };
  const savePreset = () => {
    if (!presetName.trim()) return;
    updatePreferences((p) => {
      p.chart.indicatorPresets.push({
        id: crypto.randomUUID(),
        name: presetName.trim(),
        indicators: structuredClone(indicatorSettings),
      });
    });
    setPresetName("");
  };
  const png = () => {
    const canvas = chartRef.current?.takeScreenshot();
    if (!canvas) return;
    const a = document.createElement("a");
    a.download = `${datasetId}-${interval}-${new Date().toISOString().slice(0, 10)}.png`;
    a.href = canvas.toDataURL("image/png");
    a.click();
  };
  const anchor = (x: number, y: number): Anchor | null => {
    const t = chartRef.current?.timeScale().coordinateToTime(x),
      p = seriesRef.current?.coordinateToPrice(y);
    return typeof t === "number" && p != null ? { time: t, price: p } : null;
  };
  const add = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!tool) return;
    const r = e.currentTarget.getBoundingClientRect(),
      a = anchor(e.clientX - r.left, e.clientY - r.top);
    if (!a) return;
    const next = [...pending, a];
    const n = ["text", "horizontal_line", "vertical_line"].includes(tool)
      ? 1
      : tool === "parallel_channel"
        ? 3
        : 2;
    if (next.length < n) {
      setPending(next);
      return;
    }
    save([
      ...drawings,
      { kind: tool, anchors: next, text: annotation, source: "USER_GENERATED" },
    ]);
    setPending([]);
    setTool("");
  };
  const xy = (a: Anchor) => ({
    x: Number(
      chartRef.current?.timeScale().timeToCoordinate(a.time as UTCTimestamp) ??
        -999,
    ),
    y: Number(seriesRef.current?.priceToCoordinate(a.price) ?? -999),
  });
  return (
    <section
      className="interactive-chart"
      data-testid="interactive-chart"
      data-support-count={
        overlays.master && overlays.support ? supportLevels.length : 0
      }
      data-fibonacci-count={
        overlays.master && overlays.fibonacci ? fibLevels.length : 0
      }
      data-trend-enabled={overlays.master && overlays.trend}
      data-events-enabled={overlays.master && overlays.events}
      data-volume-enabled={overlays.master && overlays.volume}
      ref={box}
    >
      <div className="chart-toolbar">
        <b>시간봉</b>
        <button disabled={scalar} onClick={() => setMode("CANDLE")}>
          캔들
        </button>
        <button onClick={() => setMode("LINE")}>라인</button>
        {["1m", "5m", "10m", "15m", "1h", "4h", "1D", "1W"].map((t) => (
          <button
            key={t}
            disabled={
              !onInterval ||
              (scalar && t !== "1D") ||
              (availableIntervals ? !availableIntervals.includes(t) : false)
            }
            title={
              !onInterval
                ? "실제 장중 봉 공급자 필요"
                : availableIntervals && !availableIntervals.includes(t)
                  ? "선택한 데이터 소스에서 지원하지 않는 시간봉"
                  : t
            }
            className={interval === t ? "active" : ""}
            onClick={() => onInterval?.(t)}
          >
            {t}
          </button>
        ))}
        <b>지표 {indicatorSettings.filter((x) => x.enabled).length}</b>
        <b>보기</b>
        <select
          aria-label="표시 범위"
          value={range}
          onChange={(e) => setRange(e.target.value)}
        >
          <option value="ALL">전체</option>
          <option value="60">60개 봉</option>
          <option value="252">252개 봉</option>
        </select>
        <button onClick={() => chartRef.current?.timeScale().fitContent()}>
          초기화
        </button>
        <button
          onClick={() => {
            if (document.fullscreenElement) void document.exitFullscreen();
            else void box.current?.requestFullscreen();
          }}
        >
          전체화면
        </button>
        <button onClick={png}>PNG</button>
      </div>
      <details className="indicator-controls">
        <summary>지표 · 다중 선택 · 매개변수 · 프리셋</summary>
        <div className="indicator-grid">
          {INDICATORS.map((name) => {
            const setting = indicatorSettings.find((x) => x.name === name);
            return (
              <label key={name}>
                <input
                  type="checkbox"
                  disabled={scalar}
                  checked={Boolean(setting?.enabled)}
                  onChange={() => toggleIndicator(name)}
                />
                {name}
                {setting && (
                  <>
                    <input
                      aria-label={`${name} 기간`}
                      type="number"
                      min="2"
                      max="252"
                      value={setting.parameters.period ?? 20}
                      onChange={(e) =>
                        persistIndicators(
                          indicatorSettings.map((x) =>
                            x.id === setting.id
                              ? {
                                  ...x,
                                  parameters: {
                                    ...x.parameters,
                                    period: Number(e.target.value),
                                  },
                                }
                              : x,
                          ),
                        )
                      }
                    />
                    {name === "MACD" &&
                      ([
                        ["fast", 12],
                        ["slow", 26],
                        ["signal", 9],
                      ] as const).map(([parameter, fallback]) => (
                        <input
                          key={parameter}
                          aria-label={`MACD ${parameter}`}
                          type="number"
                          min="2"
                          max="100"
                          value={setting.parameters[parameter] ?? fallback}
                          onChange={(e) =>
                            persistIndicators(
                              indicatorSettings.map((x) =>
                                x.id === setting.id
                                  ? {
                                      ...x,
                                      parameters: {
                                        ...x.parameters,
                                        [parameter]: Number(e.target.value),
                                      },
                                    }
                                  : x,
                              ),
                            )
                          }
                        />
                      ))}
                  </>
                )}
              </label>
            );
          })}
        </div>
        <div className="chart-toolbar">
          <input
            aria-label="지표 프리셋 이름"
            value={presetName}
            onChange={(e) => setPresetName(e.target.value)}
            placeholder="프리셋 이름"
          />
          <button onClick={savePreset}>현재 지표 저장</button>
          {readPreferences().chart.indicatorPresets.map((preset) => (
            <span key={preset.id}>
              <button
                onClick={() =>
                  persistIndicators(structuredClone(preset.indicators))
                }
              >
                {preset.name}
              </button>
              <button
                aria-label={`${preset.name} 덮어쓰기`}
                onClick={() =>
                  updatePreferences((p) => {
                    const target = p.chart.indicatorPresets.find(
                      (x) => x.id === preset.id,
                    );
                    if (target)
                      target.indicators = structuredClone(indicatorSettings);
                  })
                }
              >
                현재값 저장
              </button>
              <button
                aria-label={`${preset.name} 삭제`}
                onClick={() =>
                  updatePreferences((p) => {
                    p.chart.indicatorPresets = p.chart.indicatorPresets.filter(
                      (x) => x.id !== preset.id,
                    );
                  })
                }
              >
                ×
              </button>
            </span>
          ))}
        </div>
      </details>
      <details className="overlay-controls">
        <summary>자동 분석 · 표시 설정</summary>
        <div className="chart-toolbar">
          <label>
            <input
              type="checkbox"
              aria-label="자동 분석 전체 ON/OFF"
              checked={overlays.master}
              onChange={(e) => changeOverlay("master", e.target.checked)}
            />
            자동 분석 전체 ON/OFF
          </label>
          {(
            [
              ["support", "자동 지지/저항"],
              ["trend", "자동 추세선"],
              ["fibonacci", "자동 피보나치"],
              ["events", "이벤트 마커"],
              ["volume", "거래량"],
              ["labels", "자동 수준 라벨"],
            ] as const
          ).map(([key, label]) => (
            <label key={key}>
              <input
                type="checkbox"
                aria-label={label}
                checked={overlays[key]}
                onChange={(e) => changeOverlay(key, e.target.checked)}
              />
              {label}
            </label>
          ))}
          <select
            aria-label="자동 수준 밀도"
            value={overlays.density}
            onChange={(e) => changeOverlay("density", e.target.value)}
          >
            <option value="major">주요 수준만</option>
            <option value="near">현재가 근처</option>
            <option value="all">전체</option>
          </select>
        </div>
        <small>
          표시 기준: 보조 계열 마지막 종가 · 근처는 ±3% 화면 필터 · 모델/수준
          변경 없음
        </small>
      </details>
      {overlays.master && overlays.labels && (
        <div className="overlay-legend" aria-label="자동 수준 라벨 목록">
          {[
            ...(overlays.support
              ? supportLevels.map((x) => ({ ...x, label: "지지/저항" }))
              : []),
            ...(overlays.fibonacci ? fibLevels : []),
          ].map((x, i) => (
            <span key={i}>
              자동 {x.label.replace("fib_", "피보나치 ")}: {x.price.toFixed(3)}
            </span>
          ))}
        </div>
      )}
      <div className="chart-toolbar">
        <b>그리기</b>
        <select
          aria-label="그리기 도구"
          value={tool}
          onChange={(e) => {
            setTool(e.target.value);
            setPending([]);
          }}
        >
          <option value="">그리기 선택</option>
          {Object.entries(tools).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <input
          aria-label="주석 내용"
          value={annotation}
          onChange={(e) => setAnnotation(e.target.value)}
        />
        <button onClick={() => save(drawings.slice(0, -1))}>마지막 삭제</button>
        <button onClick={() => save([])}>그리기 지우기</button>
        <span>
          {tool
            ? `${tools[tool]}: 차트 지점 선택 (${pending.length})`
            : "줌 · 팬 · 크로스헤어"}
        </span>
      </div>
      {drawings.length > 0 && (
        <details>
          <summary>사용자 그리기 {drawings.length}개 · 개별 편집/삭제</summary>
          {drawings.map((drawing, i) => (
            <div className="drawing-row" key={i}>
              <b>{tools[drawing.kind]}</b>
              <input
                aria-label={`${i + 1} 그리기 메모`}
                value={drawing.text}
                onChange={(e) =>
                  save(
                    drawings.map((x, j) =>
                      j === i ? { ...x, text: e.target.value } : x,
                    ),
                  )
                }
              />
              <button onClick={() => save(drawings.filter((_, j) => j !== i))}>
                삭제
              </button>
              <small>
                USER_GENERATED · {datasetId} · {interval}
              </small>
            </div>
          ))}
        </details>
      )}
      <div className="chart-layer">
        <div ref={host} />
        {!scalar &&
          (datasetId.includes("CONTINUOUS_RESEARCH") ||
            datasetId.includes("AUTO_AUX")) && (
            <div className="chart-provenance-watermark">
              {datasetId.includes("AUTO_AUX")
                ? "자동 보조 연속선물 · 실제 CME 계약가 아님"
                : "연속 연구계열 · 실제 CME 계약가 아님"}
            </div>
          )}
        <svg
          className="drawing-layer"
          aria-label="사용자 차트 그리기"
          onClick={add}
          style={{ pointerEvents: tool ? "auto" : "none" }}
          data-revision={revision}
        >
          {drawings.map((d, i) => {
            const a = xy(d.anchors[0]),
              b = xy(d.anchors[1] ?? d.anchors[0]),
              c = xy(d.anchors[2] ?? d.anchors[0]);
            const line = (
              x1: number,
              y1: number,
              x2: number,
              y2: number,
              key = 0,
            ) => <line key={key} x1={x1} y1={y1} x2={x2} y2={y2} />;
            return (
              <g key={i} stroke="#f6c85f" fill="none" strokeWidth="1.5">
                <title>사용자 작성 · USER_GENERATED</title>
                {d.kind === "horizontal_line" ? (
                  line(0, a.y, 3000, a.y)
                ) : d.kind === "vertical_line" ? (
                  line(a.x, 0, a.x, 430)
                ) : d.kind === "rectangle" ? (
                  <rect
                    x={Math.min(a.x, b.x)}
                    y={Math.min(a.y, b.y)}
                    width={Math.abs(a.x - b.x)}
                    height={Math.abs(a.y - b.y)}
                  />
                ) : d.kind === "fibonacci" ? (
                  [0, 0.236, 0.382, 0.5, 0.618, 1].map((v, j) => (
                    <g key={j}>
                      {line(
                        a.x,
                        a.y + (b.y - a.y) * v,
                        b.x,
                        a.y + (b.y - a.y) * v,
                      )}
                      <text
                        x={b.x}
                        y={a.y + (b.y - a.y) * v}
                        fill="#f6c85f"
                        stroke="none"
                      >
                        {v}
                      </text>
                    </g>
                  ))
                ) : d.kind === "text" ? (
                  <text x={a.x} y={a.y} fill="#f6c85f" stroke="none">
                    {d.text}
                  </text>
                ) : (
                  <>
                    {line(a.x, a.y, b.x, b.y)}
                    {d.kind === "parallel_channel" &&
                      line(a.x, c.y, b.x, b.y + c.y - a.y)}
                    {d.kind === "measurement" && (
                      <text x={b.x} y={b.y} fill="#f6c85f" stroke="none">
                        {(
                          (d.anchors[1].price / d.anchors[0].price - 1) *
                          100
                        ).toFixed(2)}
                        % ·{" "}
                        {Math.round(
                          (d.anchors[1].time - d.anchors[0].time) / 86400,
                        )}
                        일
                      </text>
                    )}
                  </>
                )}
              </g>
            );
          })}
        </svg>
      </div>
      <p>
        {bars.length ? hover || `${bars.length}개 관측` : "가용 차트 자료 없음"}
      </p>
      <small>
        {source} · 자동 수준: SYSTEM_GENERATED (보조 연구) · 사용자 수준:
        USER_GENERATED (브라우저 저장)
      </small>
    </section>
  );
}
