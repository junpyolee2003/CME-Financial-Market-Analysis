"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { ko, num, pct } from "@/lib/presentation";
import {
  defaultPreferences,
  readPreferences,
  resetAllPreferences,
  resetPreferenceSection,
  savePreferences,
  subscribePreferences,
  updatePreferences,
  validateImport,
  type AlertRule,
  type AssetCode,
  type JournalEntry,
  type Position,
  type UserPreferences,
} from "@/lib/preferences";
import {
  copyJson,
  buildTechnicalIndicatorContext,
  evaluateAlerts,
  exportCsv,
  exportJson,
  journalAnalytics,
  portfolioSummary,
  printReport,
} from "@/lib/workstation";
import { Badge, Evidence } from "./evidence";

const ASSETS: AssetCode[] = ["NQ", "GC", "SI", "CL", "NG"];
const CONTRACTS = [
  "NQ",
  "MNQ",
  "GC",
  "MGC",
  "SI",
  "SIL",
  "CL",
  "MCL",
  "NG",
  "MNG",
];
const ALERT_CONDITIONS: Record<AlertRule["type"], string[]> = {
  PRICE: ["ABOVE", "BELOW", "CROSSES_ABOVE", "CROSSES_BELOW"],
  TECHNICAL: [
    "RSI_ABOVE",
    "RSI_BELOW",
    "MACD_CROSSOVER",
    "SMA_CROSSOVER",
    "BOLLINGER_ABOVE",
    "BOLLINGER_BELOW",
  ],
  STRATEGY: [
    "RESEARCH_BIAS",
    "STRATEGY_SIGNAL",
    "EXECUTION_STATUS",
    "BLOCKER_ADDED",
    "BLOCKER_REMOVED",
  ],
  DATA_HEALTH: ["STALE", "FAILURE", "RECOVERED", "SOURCE_UNAVAILABLE"],
  EVENT: [
    "ANY_VERIFIED",
    "CPI",
    "PPI",
    "PCE",
    "NFP",
    "FOMC",
    "EIA",
    "CFTC",
    "EARNINGS",
    "FUTURES_EXPIRATION",
    "OPTIONS_EXPIRATION",
    "FIRST_NOTICE_DAY",
    "LAST_TRADE_DAY",
  ],
  PORTFOLIO: ["PER_TRADE", "CLUSTER", "TOTAL", "HIGH_EVENT"],
};

function usePreferences() {
  const [preferences, setPreferences] =
    useState<UserPreferences>(defaultPreferences());
  useEffect(() => {
    setPreferences(readPreferences());
    return subscribePreferences(setPreferences);
  }, []);
  return [preferences, setPreferences] as const;
}
function mutate(
  setter: (p: UserPreferences) => void,
  fn: (p: UserPreferences) => void,
) {
  setter(updatePreferences(fn));
}

export function WatchlistTool() {
  const [p, setP] = usePreferences(),
    [name, setName] = useState(""),
    [details, setDetails] = useState<Record<string, any>>({}),
    [events, setEvents] = useState<any[]>([]);
  useEffect(() => {
    let active = true;
    void Promise.all(
      ASSETS.map(async (asset) => {
        const [state, strategy] = await Promise.all([
          api.assetState(asset),
          api.resource(`/api/v1/assets/${asset}/strategy`),
        ]);
        return [
          asset,
          {
            state: state.ok ? state.data : null,
            strategy: strategy.ok ? strategy.data : null,
          },
        ] as const;
      }),
    ).then((rows) => {
      if (active) setDetails(Object.fromEntries(rows));
    });
    void api.calendar().then((result) => {
      if (active && result.ok)
        setEvents(
          (result.data.upcoming_30_days ?? result.data.events ?? []) as any[],
        );
    });
    return () => {
      active = false;
    };
  }, []);
  const move = (group: number, index: number, delta: number) =>
    mutate(setP, (x) => {
      const rows = x.watchlists[group].assets,
        target = index + delta;
      if (target >= 0 && target < rows.length)
        [rows[index], rows[target]] = [rows[target], rows[index]];
    });
  return (
    <div className="tool-stack">
      <p>
        실제 계약 시세는 미연결입니다. 보조 EOD가 있더라도 실제 시세로 사용하지
        않습니다.
      </p>
      {p.watchlists.map((g, gi) => (
        <section className="tool-card" key={g.id}>
          <label>
            그룹 이름{" "}
            <input
              value={g.name}
              onChange={(e) =>
                mutate(setP, (x) => {
                  x.watchlists[gi].name = e.target.value;
                })
              }
            />
          </label>
          <div className="watch-grid">
            {g.assets.map((asset, ai) => (
              <article key={`${asset}-${ai}`}>
                {(() => {
                  const base = asset.startsWith("M")
                    ? asset.slice(1)
                    : asset === "SIL"
                      ? "SI"
                      : asset;
                  const item = details[base];
                  const next = events.find(
                    (event) =>
                      event.affected_assets?.includes(base) ||
                      event.assets?.includes(base),
                  );
                  return (
                    <>
                      <b>{asset}</b>
                      <small>
                        연구 {ko(item?.strategy?.research_bias)} · 전략 {ko(item?.strategy?.strategy_signal ?? item?.strategy?.tactical_signal_5D)}
                      </small>
                      <small>
                        실행 {ko(item?.strategy?.execution_status)} · 신선도 {ko(item?.strategy?.freshness_status ?? item?.strategy?.provenance?.freshness_status)}
                      </small>
                      <small>다음 이벤트 {next?.title_ko ?? "검증 일정 없음/범위 확인"}</small>
                      <small>공급자 상태 {item?.state ? "분석 API 연결" : "확인 불가"}</small>
                    </>
                  );
                })()}
                <small>
                  {asset.startsWith("M") || asset === "SIL"
                    ? "Micro"
                    : "Standard"}{" "}
                  · 실제 계약 —
                </small>
                <small>Yahoo 보조 EOD: 상품 화면에서 명시된 경우만 참고</small>
                <button onClick={() => move(gi, ai, -1)}>↑</button>
                <button onClick={() => move(gi, ai, 1)}>↓</button>
                <button
                  onClick={() =>
                    mutate(setP, (x) => {
                      x.watchlists[gi].assets.splice(ai, 1);
                    })
                  }
                >
                  제거
                </button>
              </article>
            ))}
          </div>
          <label>
            상품 추가{" "}
            <select
              defaultValue=""
              onChange={(e) => {
                const v = e.target.value;
                if (v)
                  mutate(setP, (x) => {
                    if (!x.watchlists[gi].assets.includes(v))
                      x.watchlists[gi].assets.push(v);
                  });
                e.currentTarget.value = "";
              }}
            >
              <option value="">선택</option>
              {CONTRACTS.filter((x) => !g.assets.includes(x)).map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
          <button
            disabled={p.watchlists.length === 1}
            onClick={() =>
              mutate(setP, (x) => {
                x.watchlists.splice(gi, 1);
              })
            }
          >
            그룹 삭제
          </button>
        </section>
      ))}
      <label>
        새 그룹 <input value={name} onChange={(e) => setName(e.target.value)} />
        <button
          disabled={!name.trim()}
          onClick={() => {
            mutate(setP, (x) =>
              x.watchlists.push({
                id: crypto.randomUUID(),
                name: name.trim(),
                assets: [],
              }),
            );
            setName("");
          }}
        >
          만들기
        </button>
      </label>
      <h3>최근 상품</h3>
      <p>{p.recentAssets.join(" · ")}</p>
    </div>
  );
}

export function AlertCenterTool() {
  const [p, setP] = usePreferences(),
    [type, setType] = useState<AlertRule["type"]>("EVENT"),
    [asset, setAsset] = useState("NQ"),
    [name, setName] = useState(""),
    [condition, setCondition] = useState("ANY_VERIFIED"),
    [threshold, setThreshold] = useState(""),
    [lead, setLead] = useState("1440"),
    [dateLead, setDateLead] = useState("1"),
    [timeframe, setTimeframe] = useState<"1D" | "1W">("1D"),
    [cooldown, setCooldown] = useState("60"),
    [repeating, setRepeating] = useState(true),
    [importance, setImportance] = useState("HIGH"),
    [activeStart, setActiveStart] = useState(""),
    [activeEnd, setActiveEnd] = useState(""),
    [channelStatuses, setChannelStatuses] = useState<any[]>([]),
    [status, setStatus] = useState("");
  useEffect(() => {
    void api.resource("/api/v1/notifications/status").then((result) => {
      if (result.ok) setChannelStatuses(result.data.channels ?? []);
    });
  }, []);
  const exactUnavailable = type === "PRICE";
  const add = () => {
    const rule: AlertRule = {
      id: crypto.randomUUID(),
      name: name || `${type} 알림`,
      type,
      condition,
      asset,
      threshold: threshold ? Number(threshold) : undefined,
      timeframe: type === "TECHNICAL" ? timeframe : undefined,
      leadMinutes:
        type === "EVENT" || (type === "PORTFOLIO" && condition === "HIGH_EVENT")
          ? Number(lead)
          : undefined,
      dateLeadDays:
        type === "EVENT" || (type === "PORTFOLIO" && condition === "HIGH_EVENT")
          ? Number(dateLead)
          : undefined,
      importance: type === "EVENT" ? importance : undefined,
      activeStart: activeStart || undefined,
      activeEnd: activeEnd || undefined,
      enabled: !exactUnavailable,
      repeating,
      cooldownMinutes: Number(cooldown) || 0,
      createdAt: new Date().toISOString(),
    };
    mutate(setP, (x) => x.alerts.rules.push(rule));
    setName("");
  };
  const unread = p.alerts.history.filter((x) => !x.read).length;
  return (
    <div className="tool-stack">
      <label>
        <input
          type="checkbox"
          checked={p.alerts.master}
          onChange={(e) =>
            mutate(setP, (x) => {
              x.alerts.master = e.target.checked;
            })
          }
        />{" "}
        전체 알림 ON/OFF
      </label>
      <p>
        읽지 않음 {unread} · 중복 억제는 규칙별 cooldown/once 설정을 사용합니다.
      </p>
      <div className="tool-grid">
        {Object.keys(p.alerts.categories).map((k) => (
          <label key={k}>
            <input
              type="checkbox"
              checked={p.alerts.categories[k]}
              onChange={(e) =>
                mutate(setP, (x) => {
                  x.alerts.categories[k] = e.target.checked;
                })
              }
            />
            {k}
          </label>
        ))}
      </div>
      <section className="tool-card">
        <h3>규칙 만들기</h3>
        <input
          aria-label="알림 이름"
          placeholder="규칙 이름"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <select
          aria-label="알림 유형"
          value={type}
          onChange={(e) => {
            const next = e.target.value as AlertRule["type"];
            setType(next);
            setCondition(ALERT_CONDITIONS[next][0]);
            setAsset(next === "DATA_HEALTH" ? "FRED" : "NQ");
          }}
        >
          {[
            "PRICE",
            "TECHNICAL",
            "STRATEGY",
            "DATA_HEALTH",
            "EVENT",
            "PORTFOLIO",
          ].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
        <select
          aria-label="알림 조건"
          value={condition}
          onChange={(e) => setCondition(e.target.value)}
        >
          {ALERT_CONDITIONS[type].map((item) => (
            <option key={item}>{item}</option>
          ))}
        </select>
        <select value={asset} onChange={(e) => setAsset(e.target.value)}>
          {(type === "DATA_HEALTH"
            ? [
                "FRED",
                "EIA",
                "CFTC",
                "SEC",
                "CALENDAR",
                "EARNINGS",
                "DXY",
                "VIX_VXN",
                "CME_QUOTES",
                "CME_OPTIONS",
              ]
            : ASSETS
          ).map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
        {(type === "PRICE" || type === "TECHNICAL") && (
          <input
            aria-label="알림 임계값"
            type="number"
            placeholder="임계값"
            value={threshold}
            onChange={(e) => setThreshold(e.target.value)}
          />
        )}
        {type === "TECHNICAL" && (
          <label>
            실제 가용 연구 주기{" "}
            <select value={timeframe} onChange={(e) => setTimeframe(e.target.value as "1D" | "1W")}>
              <option value="1D">일간 1D</option>
              <option value="1W">주간 1W</option>
            </select>
          </label>
        )}
        {(type === "EVENT" || (type === "PORTFOLIO" && condition === "HIGH_EVENT")) && (
          <>
            <label>정확한 시각 일정 선행 분</label>
            <input
              aria-label="이벤트 선행 분"
              type="number"
              min="0"
              value={lead}
              onChange={(e) => setLead(e.target.value)}
            />
            <label>
              날짜만 확인된 일정 선행 일수{" "}
              <input
                aria-label="날짜 일정 선행 일"
                type="number"
                min="0"
                value={dateLead}
                onChange={(e) => setDateLead(e.target.value)}
              />
            </label>
            <select value={importance} onChange={(e) => setImportance(e.target.value)}>
              <option>HIGH</option><option>MEDIUM</option><option>LOW</option>
            </select>
          </>
        )}
        <input
          aria-label="쿨다운 분"
          type="number"
          min="0"
          value={cooldown}
          onChange={(e) => setCooldown(e.target.value)}
        />
        <label><input type="checkbox" checked={repeating} onChange={(e) => setRepeating(e.target.checked)} />반복</label>
        <label>활성 시작 <input type="time" value={activeStart} onChange={(e) => setActiveStart(e.target.value)} /></label>
        <label>활성 종료 <input type="time" value={activeEnd} onChange={(e) => setActiveEnd(e.target.value)} /></label>
        <button onClick={add}>
          {exactUnavailable ? "비활성 규칙으로 기록" : "규칙 추가"}
        </button>
        {exactUnavailable && (
          <p className="warning">
            실제 CME 계약 시세가 없어 가격 규칙을 평가할 수 없습니다. Yahoo
            보조가격은 대체하지 않습니다.
          </p>
        )}
      </section>
      {p.alerts.rules.map((r, i) => (
        <article className="tool-card" key={r.id}>
          <b>{r.name}</b> <Badge value={r.type} />
          <p>
            {r.condition} · cooldown {r.cooldownMinutes}분
          </p>
          <label>
            <input
              type="checkbox"
              checked={r.enabled}
              disabled={r.type === "PRICE"}
              onChange={(e) =>
                mutate(setP, (x) => {
                  x.alerts.rules[i].enabled = e.target.checked;
                })
              }
            />
            규칙 활성
          </label>
          <label>
            반복{" "}
            <input
              type="checkbox"
              checked={r.repeating}
              onChange={(e) =>
                mutate(setP, (x) => {
                  x.alerts.rules[i].repeating = e.target.checked;
                })
              }
            />
          </label>
          <button
            onClick={() =>
              mutate(setP, (x) => {
                x.alerts.rules.splice(i, 1);
              })
            }
          >
            삭제
          </button>
        </article>
      ))}
      <h3>알림 채널</h3>
      <label>
        <input
          type="checkbox"
          checked={p.alerts.channels.inApp}
          onChange={(e) =>
            mutate(setP, (x) => {
              x.alerts.channels.inApp = e.target.checked;
            })
          }
        />
        앱 내
      </label>
      <label>
        <input
          type="checkbox"
          checked={p.alerts.channels.windows}
          onChange={async (e) => {
            if (e.target.checked && "Notification" in window)
              await Notification.requestPermission();
            mutate(setP, (x) => {
              x.alerts.channels.windows = e.target.checked;
            });
          }}
        />
        Windows/브라우저 네이티브
      </label>
      <p>
        Telegram / Email 어댑터: 설정·자격증명 없음, OFF. 외부 알림을 전송하지
        않습니다.
      </p>
      <Evidence value={{ channels: channelStatuses }} />
      <button
        onClick={() => {
          const now = new Date().toISOString();
          const records = evaluateAlerts(p, {
            now,
            exactPrices: { NQ: null },
            auxiliaryPrices: { NQ: 1 },
          });
          mutate(setP, (x) => {
            x.alerts.history.unshift(...records);
            for (const record of records) {
              const rule = x.alerts.rules.find((item) => item.id === record.ruleId);
              if (rule) rule.lastTriggeredAt = now;
            }
          });
          if (
            records.length &&
            p.alerts.channels.windows &&
            "Notification" in window &&
            Notification.permission === "granted"
          )
            for (const record of records)
              new Notification(record.title, { body: record.message });
          if (records.length && p.alerts.channels.windows)
            for (const record of records)
              void api.notifyWindows(record.title, record.message, true);
          setStatus(
            records.length
              ? `${records.length}건 기록됨`
              : "현재 조건과 일치하는 규칙 없음",
          );
        }}
      >
        현재 가용 상태로 평가
      </button>
      <span role="status">{status}</span>
      <div>
        {p.alerts.history.map((n, i) => (
          <article className="tool-card" key={n.id}>
            <b>{n.title}</b>
            <p>
              {n.triggeredAt} · {n.message}
            </p>
            <button
              onClick={() =>
                mutate(setP, (x) => {
                  x.alerts.history[i].read = !x.alerts.history[i].read;
                })
              }
            >
              {n.read ? "읽지 않음" : "읽음"}
            </button>
            <button
              onClick={() =>
                mutate(setP, (x) => {
                  x.alerts.history.splice(i, 1);
                })
              }
            >
              닫기
            </button>
          </article>
        ))}
      </div>
    </div>
  );
}

export function AlertRuntime() {
  const previous = useRef<{
    strategy?: Record<string, unknown>;
    providerStates?: Record<string, string>;
  }>({});
  useEffect(() => {
    let active = true;
    const evaluate = async () => {
      const preferences = readPreferences();
      if (!preferences.alerts.master || !preferences.alerts.rules.length) return;
      const [calendar, health, ...strategies] = await Promise.all([
        api.calendar(),
        api.resource("/api/v1/dashboard/data-status"),
        ...ASSETS.map((asset) => api.resource(`/api/v1/assets/${asset}/strategy`)),
      ]);
      if (!active) return;
      const strategy = Object.fromEntries(
        ASSETS.map((asset, index) => [
          asset,
          strategies[index].ok ? strategies[index].data : null,
        ]),
      );
      const attempts = health.ok ? health.data.provider_attempts ?? [] : [];
      const providerStates = Object.fromEntries(
        attempts.flatMap((item: any) => [
          [String(item.provider).toUpperCase(), item.status],
          [String(item.dataset_id).toUpperCase(), item.status],
        ]),
      );
      const summary = portfolioSummary(
        preferences.portfolio.accountEquity,
        preferences.portfolio.positions,
      );
      const technicalRules = preferences.alerts.rules.filter(
        (rule) => rule.enabled && rule.type === "TECHNICAL" && rule.asset,
      );
      const requested = [
        ...new Set(
          technicalRules.map((rule) => `${rule.asset}:${rule.timeframe ?? "1D"}`),
        ),
      ];
      const chartResults = await Promise.all(
        requested.map(async (key) => {
          const [asset, timeframe] = key.split(":");
          const result = await api.chart(`${asset}_CONTINUOUS_RESEARCH`, timeframe);
          return [key, result.ok ? result.data.bars ?? [] : []] as const;
        }),
      );
      if (!active) return;
      const technical = buildTechnicalIndicatorContext(
        Object.fromEntries(chartResults) as Record<string, import("@/lib/indicators").Bar[]>,
      );
      const now = new Date().toISOString();
      const records = evaluateAlerts(preferences, {
        now,
        exactPrices: {},
        ...technical,
        strategy,
        previousStrategy: previous.current.strategy,
        providerStates,
        previousProviderStates: previous.current.providerStates,
        events: calendar.ok ? ((calendar.data.events ?? []) as any[]) : [],
        portfolioRiskFraction: summary.totalRiskFraction ?? undefined,
        openPositionAssets: preferences.portfolio.positions.map((item) => item.asset),
      });
      previous.current = { strategy, providerStates };
      if (!records.length) return;
      updatePreferences((draft) => {
        draft.alerts.history.unshift(...records);
        for (const record of records) {
          const rule = draft.alerts.rules.find((item) => item.id === record.ruleId);
          if (rule) rule.lastTriggeredAt = now;
        }
      });
      if (
        preferences.alerts.channels.windows &&
        "Notification" in window &&
        Notification.permission === "granted"
      )
        for (const record of records)
          new Notification(record.title, { body: record.message });
      if (preferences.alerts.channels.windows)
        for (const record of records)
          void api.notifyWindows(record.title, record.message, true);
    };
    void evaluate();
    const timer = window.setInterval(() => void evaluate(), 60_000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);
  return null;
}

function useAssetBundle(initial = "NQ") {
  const [asset, setAsset] = useState(initial),
    [bundle, setBundle] = useState<any>(null);
  useEffect(() => {
    let alive = true;
    const load = () =>
      void Promise.all([
        api.assetState(asset),
        api.resource(`/api/v1/assets/${asset}/forecast`),
        api.resource(`/api/v1/assets/${asset}/strategy`),
        api.calendar(),
      ]).then(([state, forecast, strategy, calendar]) => {
        if (alive)
          setBundle({
            asset,
            state: state.ok ? state.data : null,
            forecast: forecast.ok ? forecast.data : null,
            strategy: strategy.ok ? strategy.data : null,
            calendar: calendar.ok ? calendar.data : null,
            asOf: new Date().toISOString(),
            source_roles: [
              "FROZEN_PART6C",
              "FROZEN_PART7",
              "CURRENT_RUNTIME_CONTEXT",
            ],
          });
      });
    load();
    const timer = window.setInterval(load, 60_000);
    window.addEventListener("cme-runtime-refresh", load);
    return () => {
      alive = false;
      window.clearInterval(timer);
      window.removeEventListener("cme-runtime-refresh", load);
    };
  }, [asset]);
  return { asset, setAsset, bundle };
}
function AssetSelect({
  asset,
  setAsset,
}: {
  asset: string;
  setAsset: (x: string) => void;
}) {
  return (
    <label>
      상품{" "}
      <select value={asset} onChange={(e) => setAsset(e.target.value)}>
        {ASSETS.map((x) => (
          <option key={x}>{x}</option>
        ))}
      </select>
    </label>
  );
}

export function PlaybookTool() {
  const { asset, setAsset, bundle } = useAssetBundle();
  const strategy = bundle?.strategy,
    forecast = bundle?.forecast,
    state = bundle?.state;
  const payload = {
    title: "Trade Playbook",
    asset,
    asOf: bundle?.asOf,
    researchView: forecast?.selected_component_by_target,
    executionReadiness: {
      research_bias: strategy?.research_bias,
      tactical_signal_5D: strategy?.tactical_signal_5D,
      tactical_signal_10D: strategy?.tactical_signal_10D,
      swing_confirmation: strategy?.swing_confirmation,
      execution_status: strategy?.execution_status,
      return_risk_levels: strategy?.return_risk_levels,
      blocker_reasons: strategy?.blocker_reasons,
    },
    currentChecks: {
      technical: state?.technical,
      fundamentals: state?.fundamentals,
      market_drivers: state?.market_drivers,
      curve: state?.curve,
      positioning: state?.positioning,
      options: state?.options,
      cross_asset: state?.cross_asset,
      events: state?.events,
      operational_scenario: state?.scenario_inputs?.payload?.operational,
    },
    limitations: ["실제 계약 가격·수량 미제공", "연구 편향은 거래 지시가 아님"],
  };
  return (
    <div className="tool-stack">
      <AssetSelect asset={asset} setAsset={setAsset} />
      <h3>연구 관점</h3>
      {forecast && (
        <>
          <p>Part 6C · 예측/벤치마크 구성요소와 경험적 분포</p>
          <Evidence value={forecast.selected_component_by_target} />
        </>
      )}
      <h3>실행 준비 상태</h3>
      {strategy && (
        <>
          <div className="metric-cards">
            {[
              ["연구 편향", strategy.research_bias],
              ["5D", strategy.tactical_signal_5D],
              ["10D", strategy.tactical_signal_10D],
              ["스윙", strategy.swing_confirmation],
              ["실행", strategy.execution_status],
            ].map(([k, v]) => (
              <div key={k}>
                <small>{k}</small>
                <b>{ko(v)}</b>
              </div>
            ))}
          </div>
          <Evidence value={strategy.return_risk_levels} />
        </>
      )}
      <h3>실행 전 반드시 확인할 사항</h3>
      <p className="warning">
        {strategy?.blocker_reasons?.map(ko).join(" · ") || "불러오는 중"}
      </p>
      <Evidence
        value={{
          technical: state?.technical,
          fundamentals: state?.fundamentals,
          market_drivers: state?.market_drivers,
          curve: state?.curve,
          positioning: state?.positioning,
          options: state?.options,
          cross_asset: state?.cross_asset,
          events: state?.events,
          operational_scenario: state?.scenario_inputs?.payload?.operational,
        }}
      />
      <ExportBar name={`${asset}-trade-playbook`} payload={payload} />
      <p>임의 종합점수 없음 · 가격/수량/거래 행동 생성 없음</p>
    </div>
  );
}

export function ScenarioTool() {
  const { asset, setAsset, bundle } = useAssetBundle();
  const [p, setP] = usePreferences();
  const states = bundle?.forecast?.monthly_states ?? [];
  const key = `scenario.${asset}.notes`;
  return (
    <div className="tool-stack">
      <AssetSelect asset={asset} setAsset={setAsset} />
      <p className="warning">
        2026년 이전 목표수익률 삼분위 상태 확률이며 미래 뉴스 사건의 인과 확률이
        아닙니다.
      </p>
      <div className="scenario-grid">
        {["Bear", "Base", "Bull"].map((label) => (
          <section className="tool-card" key={label}>
            <h3>{label}</h3>
            {states.map((s: any) => (
              <p key={s.target}>
                {s.target} {pct(s[`${label.toLowerCase()}_probability`])} · 경계{" "}
                {pct(s.historical_bear_threshold)} /{" "}
                {pct(s.historical_bull_threshold)}
              </p>
            ))}
            <label>
              조건 상태{" "}
              <select
                value={p.notes[`scenario.${asset}.${label}.status`] ?? "UNAVAILABLE"}
                onChange={(e) =>
                  mutate(setP, (x) => {
                    x.notes[`scenario.${asset}.${label}.status`] = e.target.value;
                  })
                }
              >
                <option>MET</option>
                <option>NOT_MET</option>
                <option>UNAVAILABLE</option>
              </select>
            </label>
            <label>
              사용자 조건 메모
              <textarea
                value={p.notes[`scenario.${asset}.${label}.condition`] ?? ""}
                onChange={(e) =>
                  mutate(setP, (x) => {
                    x.notes[`scenario.${asset}.${label}.condition`] = e.target.value;
                  })
                }
              />
            </label>
          </section>
        ))}
      </div>
      <Evidence
        value={{
          macro: bundle?.state?.macro,
          fundamentals: bundle?.state?.fundamentals,
          technical: bundle?.state?.technical,
          curve: bundle?.state?.curve,
          positioning: bundle?.state?.positioning,
          cross_asset: bundle?.state?.cross_asset,
          events: bundle?.state?.events,
        }}
      />
      <label>
        사용자 무효 조건
        <textarea
          value={p.notes[key] ?? ""}
          onChange={(e) =>
            mutate(setP, (x) => {
              x.notes[key] = e.target.value;
            })
          }
        />
      </label>
      <ExportBar
        name={`${asset}-scenario-center`}
        payload={{
          title: "Scenario Book",
          asOf: new Date().toISOString(),
          asset,
          semantics:
            "HISTORICAL_PRE_2026_TARGET_TERCILE_NOT_CAUSAL_EVENT_PROBABILITY",
          monthly_states: bundle?.forecast?.monthly_states,
          strategy: {
            research_bias: bundle?.strategy?.research_bias,
            tactical_signal_5D: bundle?.strategy?.tactical_signal_5D,
            tactical_signal_10D: bundle?.strategy?.tactical_signal_10D,
            swing_confirmation: bundle?.strategy?.swing_confirmation,
            execution_status: bundle?.strategy?.execution_status,
            blocker_reasons: bundle?.strategy?.blocker_reasons,
          },
          currentContext: {
            macro: bundle?.state?.macro,
            fundamentals: bundle?.state?.fundamentals,
            technical: bundle?.state?.technical,
            curve: bundle?.state?.curve,
            positioning: bundle?.state?.positioning,
            cross_asset: bundle?.state?.cross_asset,
            events: bundle?.state?.events,
            operational_scenario:
              bundle?.state?.scenario_inputs?.payload?.operational,
          },
          userConditions: Object.fromEntries(
            Object.entries(p.notes).filter(([noteKey]) =>
              noteKey.startsWith(`scenario.${asset}.`),
            ),
          ),
        }}
      />
      <p>정치 정체성 방향 매핑·선거 결과 예측 없음</p>
    </div>
  );
}

export function PortfolioTool() {
  const [p, setP] = usePreferences(),
    [form, setForm] = useState({
      asset: "NQ" as AssetCode,
      micro: false,
      direction: "LONG" as "LONG" | "SHORT",
      entry: "",
      quantity: "1",
      stop: "",
      target: "",
      contract: "",
      notes: "",
    });
  const summary = portfolioSummary(
    p.portfolio.accountEquity,
    p.portfolio.positions,
  );
  const add = () => {
    const row: Position = {
      id: crypto.randomUUID(),
      asset: form.asset,
      micro: form.micro,
      contract: form.contract || undefined,
      direction: form.direction,
      entryPrice: Number(form.entry),
      quantity: Number(form.quantity),
      stop: form.stop ? Number(form.stop) : undefined,
      target: form.target ? Number(form.target) : undefined,
      openedAt: new Date().toISOString(),
      notes: form.notes,
      sourceRole: "USER_INPUT",
    };
    mutate(setP, (x) => x.portfolio.positions.push(row));
  };
  return (
    <div className="tool-stack">
      <p>
        사용자 입력은 연구 모델로 전송되지 않습니다. 검증 계약 승수·실제
        기준가격이 없어 정확한 달러 P&amp;L/위험은 차단됩니다.
      </p>
      <label>
        계좌자산 · USER_INPUT{" "}
        <input
          type="number"
          value={p.portfolio.accountEquity ?? ""}
          onChange={(e) =>
            mutate(setP, (x) => {
              x.portfolio.accountEquity = e.target.value
                ? Number(e.target.value)
                : undefined;
            })
          }
        />
      </label>
      <div className="form-grid">
        <select
          value={form.asset}
          onChange={(e) =>
            setForm({ ...form, asset: e.target.value as AssetCode })
          }
        >
          {ASSETS.map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
        <label>
          <input
            type="checkbox"
            checked={form.micro}
            onChange={(e) => setForm({ ...form, micro: e.target.checked })}
          />
          Micro
        </label>
        <input
          placeholder="계약 식별자"
          value={form.contract}
          onChange={(e) => setForm({ ...form, contract: e.target.value })}
        />
        <select
          value={form.direction}
          onChange={(e) =>
            setForm({ ...form, direction: e.target.value as "LONG" | "SHORT" })
          }
        >
          <option>LONG</option>
          <option>SHORT</option>
        </select>
        <input
          aria-label="진입가"
          type="number"
          placeholder="진입가"
          value={form.entry}
          onChange={(e) => setForm({ ...form, entry: e.target.value })}
        />
        <input
          aria-label="수량"
          type="number"
          placeholder="수량"
          value={form.quantity}
          onChange={(e) => setForm({ ...form, quantity: e.target.value })}
        />
        <input
          placeholder="손절"
          type="number"
          value={form.stop}
          onChange={(e) => setForm({ ...form, stop: e.target.value })}
        />
        <input
          placeholder="목표"
          type="number"
          value={form.target}
          onChange={(e) => setForm({ ...form, target: e.target.value })}
        />
        <input
          placeholder="포지션 메모"
          value={form.notes}
          onChange={(e) => setForm({ ...form, notes: e.target.value })}
        />
        <button disabled={!form.entry || !form.quantity} onClick={add}>
          포지션 추가
        </button>
      </div>
      <Evidence value={summary} />
      {p.portfolio.positions.map((position, i) => (
        <article className="tool-card" key={position.id}>
          <b>
            {position.asset} {position.direction} × {position.quantity}
          </b>
          <p>
            진입 {position.entryPrice} · 손절 {num(position.stop)} · USER_INPUT
          </p>
          <button
            onClick={() =>
              mutate(setP, (x) => {
                x.portfolio.positions.splice(i, 1);
              })
            }
          >
            삭제
          </button>
        </article>
      ))}
      <ExportBar
        name="portfolio-risk-summary"
        payload={{ asOf: new Date().toISOString(), ...summary }}
        rows={summary.positions as unknown as Record<string, unknown>[]}
      />
    </div>
  );
}

export function JournalTool() {
  const [p, setP] = usePreferences(),
    { asset, setAsset, bundle } = useAssetBundle(),
    [thesis, setThesis] = useState(""),
    [invalidation, setInvalidation] = useState(""),
    [selected, setSelected] = useState(""),
    [filter, setFilter] = useState("ALL"),
    [entryForm, setEntryForm] = useState({
      contract: "",
      micro: false,
      direction: "LONG" as "LONG" | "SHORT",
      price: "",
      quantity: "",
      stop: "",
      targets: "",
      plannedRisk: "",
      tags: "",
    }),
    [exit, setExit] = useState({
      price: "",
      reason: "MANUAL" as "STOP" | "TARGET" | "MANUAL" | "OTHER",
      adhered: true,
      note: "",
    });
  const create = () => {
    const entry: JournalEntry = {
      id: crypto.randomUUID(),
      createdAt: new Date().toISOString(),
      asset: asset as AssetCode,
      contract: entryForm.contract || undefined,
      micro: entryForm.micro,
      direction: entryForm.direction,
      entryPrice: entryForm.price ? Number(entryForm.price) : undefined,
      quantity: entryForm.quantity ? Number(entryForm.quantity) : undefined,
      stop: entryForm.stop ? Number(entryForm.stop) : undefined,
      targets: entryForm.targets
        .split(",")
        .map(Number)
        .filter(Number.isFinite),
      thesis,
      invalidation,
      plannedRisk: entryForm.plannedRisk
        ? Number(entryForm.plannedRisk)
        : undefined,
      tags: entryForm.tags
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean),
      archived: false,
      snapshot: structuredClone({
        asOf: new Date().toISOString(),
        ...bundle,
        portfolio: portfolioSummary(
          p.portfolio.accountEquity,
          p.portfolio.positions,
        ),
        chartState: p.chart,
        sourceRole: "IMMUTABLE_VISIBLE_CONTEXT_SNAPSHOT",
      }),
    };
    mutate(setP, (x) => x.journal.unshift(entry));
    setSelected(entry.id);
    setThesis("");
    setInvalidation("");
  };
  const current = p.journal.find((x) => x.id === selected);
  const visible = p.journal.filter(
    (item) =>
      filter === "ALL" ||
      (filter === "OPEN" && !item.exit) ||
      (filter === "CLOSED" && Boolean(item.exit)) ||
      item.asset === filter,
  );
  return (
    <div className="tool-stack">
      <AssetSelect asset={asset} setAsset={setAsset} />
      <div className="form-grid">
        <input
          placeholder="계약 식별자"
          value={entryForm.contract}
          onChange={(e) =>
            setEntryForm({ ...entryForm, contract: e.target.value })
          }
        />
        <label>
          <input
            type="checkbox"
            checked={entryForm.micro}
            onChange={(e) =>
              setEntryForm({ ...entryForm, micro: e.target.checked })
            }
          />
          Micro
        </label>
        <select
          value={entryForm.direction}
          onChange={(e) =>
            setEntryForm({
              ...entryForm,
              direction: e.target.value as "LONG" | "SHORT",
            })
          }
        >
          <option>LONG</option>
          <option>SHORT</option>
        </select>
        <input
          aria-label="일지 진입가"
          type="number"
          placeholder="진입가"
          value={entryForm.price}
          onChange={(e) =>
            setEntryForm({ ...entryForm, price: e.target.value })
          }
        />
        <input
          aria-label="일지 수량"
          type="number"
          placeholder="수량"
          value={entryForm.quantity}
          onChange={(e) =>
            setEntryForm({ ...entryForm, quantity: e.target.value })
          }
        />
        <input
          type="number"
          placeholder="손절"
          value={entryForm.stop}
          onChange={(e) =>
            setEntryForm({ ...entryForm, stop: e.target.value })
          }
        />
        <input
          placeholder="목표들 (쉼표)"
          value={entryForm.targets}
          onChange={(e) =>
            setEntryForm({ ...entryForm, targets: e.target.value })
          }
        />
        <input
          type="number"
          placeholder="계획 위험 · USER_INPUT"
          value={entryForm.plannedRisk}
          onChange={(e) =>
            setEntryForm({ ...entryForm, plannedRisk: e.target.value })
          }
        />
        <input
          placeholder="태그 (쉼표)"
          value={entryForm.tags}
          onChange={(e) =>
            setEntryForm({ ...entryForm, tags: e.target.value })
          }
        />
      </div>
      <label>
        사용자 논지
        <textarea value={thesis} onChange={(e) => setThesis(e.target.value)} />
      </label>
      <label>
        무효 조건
        <textarea
          value={invalidation}
          onChange={(e) => setInvalidation(e.target.value)}
        />
      </label>
      <button disabled={!bundle || !thesis.trim()} onClick={create}>
        현재 보이는 맥락을 불변 스냅샷으로 기록
      </button>
      <Evidence value={journalAnalytics(p.journal)} />
      <label>
        필터{" "}
        <select value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="ALL">전체</option><option value="OPEN">진행</option><option value="CLOSED">종료</option>
          {ASSETS.map((item) => <option key={item}>{item}</option>)}
        </select>
      </label>
      <div className="journal-list">
        {visible.map((entry) => (
          <button
            className={selected === entry.id ? "active" : ""}
            key={entry.id}
            onClick={() => setSelected(entry.id)}
          >
            {entry.createdAt.slice(0, 16)} · {entry.asset} ·{" "}
            {entry.exit ? "종료" : "진행"}
          </button>
        ))}
      </div>
      {current && (
        <section className="tool-card">
          <h3>{current.asset} 거래 일지</h3>
          <label>
            논지
            <textarea
              value={current.thesis}
              onChange={(e) =>
                mutate(setP, (x) => {
                  x.journal.find((j) => j.id === current.id)!.thesis =
                    e.target.value;
                })
              }
            />
          </label>
          <label>
            태그
            <input
              value={current.tags.join(",")}
              onChange={(e) =>
                mutate(setP, (x) => {
                  x.journal.find((j) => j.id === current.id)!.tags =
                    e.target.value
                      .split(",")
                      .map((v) => v.trim())
                      .filter(Boolean);
                })
              }
            />
          </label>
          <details>
            <summary>작성 당시 불변 맥락</summary>
            <Evidence value={current.snapshot} />
          </details>
          {!current.exit && (
            <div className="form-grid">
              <input aria-label="종료 가격" type="number" placeholder="종료 가격" value={exit.price} onChange={(e) => setExit({ ...exit, price: e.target.value })} />
              <select value={exit.reason} onChange={(e) => setExit({ ...exit, reason: e.target.value as typeof exit.reason })}>
                <option>STOP</option><option>TARGET</option><option>MANUAL</option><option>OTHER</option>
              </select>
              <label><input type="checkbox" checked={exit.adhered} onChange={(e) => setExit({ ...exit, adhered: e.target.checked })} />계획 준수</label>
              <textarea placeholder="회고" value={exit.note} onChange={(e) => setExit({ ...exit, note: e.target.value })} />
              <button
                onClick={() =>
                  mutate(setP, (x) => {
                    x.journal.find((j) => j.id === current.id)!.exit = {
                      at: new Date().toISOString(),
                      price: exit.price ? Number(exit.price) : undefined,
                      reason: exit.reason,
                      note: exit.note,
                      adheredToPlan: exit.adhered,
                      holdingMinutes: Math.floor(
                        (Date.now() - Date.parse(current.createdAt)) / 60000,
                      ),
                    };
                  })
                }
              >
                종료 기록
              </button>
              <small>검증된 계약 승수가 없어 실현 달러 P&amp;L은 계산하지 않습니다.</small>
            </div>
          )}
          <button
            onClick={() =>
              mutate(setP, (x) => {
                x.journal.find((j) => j.id === current.id)!.archived = true;
              })
            }
          >
            보관
          </button>
          <button
            onClick={() => {
              mutate(setP, (x) => {
                x.journal.splice(
                  x.journal.findIndex((j) => j.id === current.id),
                  1,
                );
              });
              setSelected("");
            }}
          >
            삭제
          </button>
          <ExportBar name={`journal-${current.id}`} payload={current} />
        </section>
      )}
      <ExportBar
        name="trade-journal-table"
        payload={{
          asOf: new Date().toISOString(),
          sourceRole: "USER_TRADE_JOURNAL_NOT_MODEL_OOS",
          entries: visible,
          analytics: journalAnalytics(p.journal),
        }}
        rows={visible as unknown as Record<string, unknown>[]}
      />
    </div>
  );
}

export function ReportsTool() {
  const { asset, setAsset, bundle } = useAssetBundle();
  const [p] = usePreferences();
  const [allAssets, setAllAssets] = useState<any>(null);
  useEffect(() => {
    let active = true;
    const load = () =>
      void Promise.all([
        api.macroOverview(),
        api.calendar(),
        api.resource("/api/v1/dashboard/data-status"),
        ...ASSETS.flatMap((asset) => [
          api.resource(`/api/v1/assets/${asset}/forecast`),
          api.resource(`/api/v1/assets/${asset}/strategy`),
          api.assetState(asset),
        ]),
      ]).then(([macro, calendar, status, ...assetRows]) => {
        if (!active) return;
        setAllAssets({
          macro: macro.ok ? macro.data : null,
          calendar: calendar.ok ? calendar.data : null,
          providerHealth: status.ok ? status.data : null,
          assets: Object.fromEntries(
            ASSETS.map((asset, index) => {
              const [forecast, strategy, state] = assetRows.slice(
                index * 3,
                index * 3 + 3,
              );
              return [
                asset,
                {
                  forecast: forecast.ok ? forecast.data : null,
                  strategy: strategy.ok ? strategy.data : null,
                  state: state.ok ? state.data : null,
                },
              ];
            }),
          ),
        });
      });
    load();
    const timer = window.setInterval(load, 60_000);
    window.addEventListener("cme-runtime-refresh", load);
    return () => {
      active = false;
      window.clearInterval(timer);
      window.removeEventListener("cme-runtime-refresh", load);
    };
  }, []);
  const assetSummaries = Object.fromEntries(
    ASSETS.map((code) => {
      const row = allAssets?.assets?.[code];
      return [
        code,
        {
          research_bias: row?.strategy?.research_bias,
          tactical_signal_5D: row?.strategy?.tactical_signal_5D,
          tactical_signal_10D: row?.strategy?.tactical_signal_10D,
          swing_confirmation: row?.strategy?.swing_confirmation,
          execution_status: row?.strategy?.execution_status,
          blocker_reasons: row?.strategy?.blocker_reasons,
          operational_context:
            row?.state?.scenario_inputs?.payload?.operational?.ordinal_context,
          fast_direction:
            row?.state?.scenario_inputs?.payload?.operational?.fast_market_overlay
              ?.directional_state,
          fast_volatility:
            row?.state?.scenario_inputs?.payload?.operational?.fast_market_overlay
              ?.volatility_state,
          strategy_modifier:
            row?.state?.scenario_inputs?.payload?.operational
              ?.operational_strategy_modifier?.action_modifier,
        },
      ];
    }),
  );
  const currentPlaybook = {
    asset,
    researchView: bundle?.forecast?.selected_component_by_target,
    strategy: {
      research_bias: bundle?.strategy?.research_bias,
      tactical_signal_5D: bundle?.strategy?.tactical_signal_5D,
      tactical_signal_10D: bundle?.strategy?.tactical_signal_10D,
      swing_confirmation: bundle?.strategy?.swing_confirmation,
      execution_status: bundle?.strategy?.execution_status,
      blocker_reasons: bundle?.strategy?.blocker_reasons,
      return_risk_levels: bundle?.strategy?.return_risk_levels,
    },
    currentChecks: {
      macro: bundle?.state?.macro,
      technical: bundle?.state?.technical,
      fundamentals: bundle?.state?.fundamentals,
      market_drivers: bundle?.state?.market_drivers,
      curve: bundle?.state?.curve,
      positioning: bundle?.state?.positioning,
      options: bundle?.state?.options,
      cross_asset: bundle?.state?.cross_asset,
      events: bundle?.state?.events,
      operational_scenario:
        bundle?.state?.scenario_inputs?.payload?.operational,
    },
  };
  const selectedAssetEvent =
    (bundle?.calendar?.upcoming_30_days ?? []).find(
      (event: any) =>
        event?.importance === "HIGH" &&
        Array.isArray(event?.affected_assets) &&
        event.affected_assets.includes(asset),
    ) ??
    (bundle?.calendar?.upcoming_30_days ?? []).find(
      (event: any) =>
        Array.isArray(event?.affected_assets) &&
        event.affected_assets.includes(asset),
    ) ??
    null;
  const reports = {
    "Daily Brief": {
      macro: allAssets?.macro,
      assets: assetSummaries,
      events: (allAssets?.calendar?.upcoming_7_days ?? []).slice(0, 12),
      portfolio: portfolioSummary(
        p.portfolio.accountEquity,
        p.portfolio.positions,
      ),
      limitations:
        "실제 CME 계약 가격·옵션 권한 미연결. Yahoo 장기 보조자료와 Binance 장중 proxy를 구분해 사용.",
    },
    "Weekly Strategy Update": {
      assets: assetSummaries,
      changeStatus: "기록된 이전 스냅샷 없이는 변화 생성 안 함",
      events: (allAssets?.calendar?.upcoming_30_days ?? []).slice(0, 20),
      portfolio: portfolioSummary(
        p.portfolio.accountEquity,
        p.portfolio.positions,
      ),
      dataLimitations:
        "실제 CME 계약가격·CME 옵션 미연결. 일부 미래 일정은 공식 소스 확인 범위까지만 제공.",
    },
    "Event Note": {
      asset,
      event: selectedAssetEvent,
      consensus: selectedAssetEvent?.consensus ?? null,
      actual: selectedAssetEvent?.actual ?? null,
      provenance: selectedAssetEvent?.source_role ?? "VERIFIED_CALENDAR",
    },
    "Trade Playbook Report": currentPlaybook,
    "Portfolio Risk Summary": portfolioSummary(
      p.portfolio.accountEquity,
      p.portfolio.positions,
    ),
    "Post-Trade Review": p.journal.filter((x) => x.exit),
  };
  const [kind, setKind] = useState<keyof typeof reports>("Daily Brief");
  return (
    <div className="tool-stack">
      <select
        value={kind}
        onChange={(e) => setKind(e.target.value as keyof typeof reports)}
      >
        {Object.keys(reports).map((x) => (
          <option key={x} value={x}>
            {(
              {
                "Daily Brief": "일일 브리프",
                "Weekly Strategy Update": "주간 전략 업데이트",
                "Event Note": "이벤트 노트",
                "Trade Playbook Report": "거래 검토서",
                "Portfolio Risk Summary": "포트폴리오 리스크 요약",
                "Post-Trade Review": "거래 회고",
              } as Record<string, string>
            )[x] ?? x}
          </option>
        ))}
      </select>
      {(kind === "Event Note" || kind === "Trade Playbook Report") && (
        <>
          <p>단일상품 보고서 대상</p>
          <AssetSelect asset={asset} setAsset={setAsset} />
        </>
      )}
      <p>
        생성시각 {new Date().toISOString()} · 동결 연구/보조/USER_INPUT/미제공
        상태를 그대로 표시합니다.
      </p>
      {!allAssets || !bundle ? (
        <p role="status">최신 매크로·상품·캘린더 데이터를 불러오는 중입니다.</p>
      ) : (
        <>
          <Evidence value={reports[kind]} />
          <ExportBar
            name={kind.replaceAll(" ", "-").toLowerCase()}
            payload={{
              title: kind,
              asOf: new Date().toISOString(),
              data: reports[kind],
              labels: {
                frozenResearch: true,
                auxiliaryNotActual: true,
                userInput: true,
              },
            }}
          />
        </>
      )}
    </div>
  );
}

export function SettingsTool() {
  const [p, setP] = usePreferences(),
    [text, setText] = useState(""),
    [status, setStatus] = useState("");
  const importData = () => {
    try {
      const next = validateImport(text);
      setP(savePreferences(next));
      setStatus("검증 후 가져오기 완료");
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "가져오기 실패");
    }
  };
  const backup = async () => {
    const result = await api.saveUserState("preferences", p);
    setStatus(
      result.ok
        ? "프로젝트 로컬 사용자 데이터에 백업 완료"
        : result.error.messageKo,
    );
  };
  const restore = async () => {
    const result = await api.resource("/api/v1/user-state/preferences");
    if (!result.ok || !result.data.payload) {
      setStatus(result.ok ? "복원할 백업이 없습니다." : result.error.messageKo);
      return;
    }
    try {
      const next = validateImport(JSON.stringify(result.data.payload));
      setP(savePreferences(next));
      setStatus("검증된 프로젝트 로컬 백업 복원 완료");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "백업 검증 실패");
    }
  };
  return (
    <div className="tool-stack">
      <h3>사용자 설정 v{p.version}</h3>
      <p>
        단일 스키마 · 브라우저 로컬 저장 · 비밀키 저장 금지 · 동결 모델과 분리
      </p>
      <label>
        밀도{" "}
        <select
          value={p.ui.density}
          onChange={(e) =>
            mutate(setP, (x) => {
              x.ui.density = e.target.value as "compact" | "comfortable";
            })
          }
        >
          <option value="compact">컴팩트</option>
          <option value="comfortable">여유</option>
        </select>
      </label>
      <label>
        <input
          type="checkbox"
          checked={p.shortcuts.enabled}
          onChange={(e) =>
            mutate(setP, (x) => {
              x.shortcuts.enabled = e.target.checked;
            })
          }
        />
        키보드 단축키 사용
      </label>
      <Evidence value={p.shortcuts.bindings} />
      <div className="form-grid">
        {Object.entries(p.shortcuts.bindings)
          .filter(([action]) => action !== "search")
          .map(([action, key]) => (
            <label key={action}>
              {action}{" "}
              <input
                aria-label={`${action} 단축키`}
                value={key}
                maxLength={1}
                onChange={(e) =>
                  mutate(setP, (x) => {
                    if (e.target.value)
                      x.shortcuts.bindings[action] = e.target.value.slice(-1);
                  })
                }
              />
            </label>
          ))}
      </div>
      <p>입력창/선택/편집 중에는 단축키가 실행되지 않습니다.</p>
      <button
        onClick={() =>
          setStatus(
            exportJson("cme-user-preferences", p)
              ? "설정 JSON 다운로드를 시작했습니다."
              : "설정 JSON 내보내기에 실패했습니다.",
          )
        }
      >
        설정 JSON 내보내기
      </button>
      <button onClick={() => void backup()}>프로젝트 로컬 백업</button>
      <button onClick={() => void restore()}>프로젝트 로컬 백업 복원</button>
      <small>
        data/runtime/user-data/preferences.json · Git 제외 · 연구 모델 입력 아님
      </small>
      <textarea
        aria-label="설정 JSON 가져오기"
        placeholder="내보낸 JSON 붙여넣기"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <button disabled={!text} onClick={importData}>
        검증 후 가져오기
      </button>
      <span role="status">{status}</span>
      <h3>부분 초기화</h3>
      {(
        [
          "watchlists",
          "chart",
          "layouts",
          "shortcuts",
          "alerts",
          "portfolio",
          "journal",
          "report",
          "ui",
        ] as const
      ).map((s) => (
        <button key={s} onClick={() => setP(resetPreferenceSection(s))}>
          {s} 초기화
        </button>
      ))}
      <button
        onClick={() => {
          if (confirm("모든 사용자 설정을 초기화할까요?"))
            setP(resetAllPreferences());
        }}
      >
        전체 사용자 설정 초기화
      </button>
    </div>
  );
}

export function LayoutTool() {
  const [p, setP] = usePreferences(),
    [name, setName] = useState(""),
    [asset, setAsset] = useState<AssetCode>("NQ");
  const activeId = p.layouts.activeByAsset[asset] ?? p.layouts.presets[0]?.id;
  const active = p.layouts.presets.find((x) => x.id === activeId);
  const editActive = (draft: UserPreferences) =>
    draft.layouts.presets.find((x) => x.id === activeId)!;
  return (
    <div className="tool-stack">
      <p>12열 공통 그리드 위에 사용자 표시 순서·숨김·크기를 저장합니다.</p>
      <label>
        상품별 레이아웃{" "}
        <select value={asset} onChange={(e) => setAsset(e.target.value as AssetCode)}>
          {ASSETS.map((item) => <option key={item}>{item}</option>)}
        </select>
      </label>
      <label>
        프리셋{" "}
        <select
          value={activeId}
          onChange={(e) =>
            mutate(setP, (x) => {
              x.layouts.activeByAsset[asset] = e.target.value;
            })
          }
        >
          {p.layouts.presets.map((preset) => (
            <option key={preset.id} value={preset.id}>{preset.name}</option>
          ))}
        </select>
      </label>
      {active?.order.map((panel, i) => (
        <article className="tool-card" key={panel}>
          <b>{panel}</b>
          <label>
            <input
              type="checkbox"
              checked={!active.hidden.includes(panel)}
              onChange={(e) =>
                mutate(setP, (x) => {
                  const a = editActive(x);
                  a.hidden = e.target.checked
                    ? a.hidden.filter((v) => v !== panel)
                    : [...a.hidden, panel];
                })
              }
            />
            표시
          </label>
          <button
            onClick={() =>
              mutate(setP, (x) => {
                const a = editActive(x);
                if (i)
                  [a.order[i - 1], a.order[i]] = [a.order[i], a.order[i - 1]];
              })
            }
          >
            ↑
          </button>
          <button
            onClick={() =>
              mutate(setP, (x) => {
                const a = editActive(x);
                if (i < a.order.length - 1)
                  [a.order[i + 1], a.order[i]] = [a.order[i], a.order[i + 1]];
              })
            }
          >
            ↓
          </button>
          <label>
            폭{" "}
            <input
              type="range"
              min="3"
              max="12"
              value={active.widths[panel] ?? 12}
              onChange={(e) =>
                mutate(setP, (x) => {
                  editActive(x).widths[panel] = Number(e.target.value);
                })
              }
            />
          </label>
          <label>
            최소 높이{" "}
            <input
              type="range"
              min="0"
              max="900"
              step="50"
              value={active.heights[panel] ?? 0}
              onChange={(e) =>
                mutate(setP, (x) => {
                  editActive(x).heights[panel] = Number(e.target.value);
                })
              }
            />
          </label>
        </article>
      ))}
      <label>
        새 이름 <input value={name} onChange={(e) => setName(e.target.value)} />
        <button
          disabled={!name}
          onClick={() => {
            mutate(setP, (x) => {
              const id = crypto.randomUUID();
              x.layouts.presets.push({
                ...structuredClone(editActive(x)),
                id,
                name,
              });
              x.layouts.activeByAsset[asset] = id;
            });
            setName("");
          }}
        >
          현재 레이아웃 저장
        </button>
      </label>
      <button
        disabled={!active || active.id === "default"}
        onClick={() =>
          mutate(setP, (x) => {
            x.layouts.presets = x.layouts.presets.filter((v) => v.id !== activeId);
            x.layouts.activeByAsset[asset] = "default";
          })
        }
      >
        현재 프리셋 삭제
      </button>
      <button onClick={() => setP(resetPreferenceSection("layouts"))}>
        기본 레이아웃 복원
      </button>
    </div>
  );
}

export function ExportBar({
  name,
  payload,
  rows,
}: {
  name: string;
  payload: unknown;
  rows?: Record<string, unknown>[];
}) {
  const [status, setStatus] = useState("");
  const fileStatus = (label: string, ok: boolean) =>
    setStatus(
      ok
        ? `${label} 다운로드를 시작했습니다.`
        : `${label} 내보내기에 실패했습니다.`,
    );
  return (
    <div className="export-bar">
      <button onClick={() => fileStatus("JSON", exportJson(name, payload))}>
        JSON
      </button>
      {rows && (
        <button onClick={() => fileStatus("CSV", exportCsv(name, rows))}>
          CSV
        </button>
      )}
      <button
        onClick={() => {
          void copyJson(payload)
            .then((mode) =>
              setStatus(
                mode === "CLIPBOARD_API"
                  ? "클립보드 복사 완료"
                  : "클립보드 복사 완료 · 브라우저 호환 모드",
              ),
            )
            .catch(() =>
              setStatus("클립보드 권한이 차단되어 복사하지 못했습니다."),
            );
        }}
      >
        Clipboard
      </button>
      <button
        onClick={() =>
          setStatus(
            printReport(name, payload)
              ? "인쇄 창을 열었습니다. PDF 저장은 인쇄 창에서 선택하세요."
              : "인쇄 창을 열지 못했습니다. 브라우저 인쇄 권한을 확인하세요.",
          )
        }
      >
        PDF / 인쇄
      </button>
      <button
        onClick={() =>
          setStatus("PNG 파일은 상품 분석 차트 상단의 PNG 버튼에서 저장합니다.")
        }
      >
        PNG 위치 안내
      </button>
      <span role="status" aria-live="polite">
        {status}
      </span>
    </div>
  );
}

export const TOOL_COMPONENTS: Record<string, () => React.ReactNode> = {
  관심상품: () => <WatchlistTool />,
  알림: () => <AlertCenterTool />,
  "거래 검토서": () => <PlaybookTool />,
  "시나리오 센터": () => <ScenarioTool />,
  포트폴리오: () => <PortfolioTool />,
  "거래 일지": () => <JournalTool />,
  "보고서 / 내보내기": () => <ReportsTool />,
  레이아웃: () => <LayoutTool />,
  설정: () => <SettingsTool />,
};
