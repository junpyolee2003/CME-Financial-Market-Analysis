"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ko } from "@/lib/presentation";
import { Evidence, Badge } from "./evidence";
import { ExportBar } from "./workstation-tools";
export function StatusWorkspace() {
  const [providers, setProviders] = useState<any[]>([]),
    [runtime, setRuntime] = useState<any>(null),
    [error, setError] = useState("");
  useEffect(() => {
    const load = () => {
      void api.resource("/api/v1/providers").then((r) => {
        if (r.ok) {
          setProviders(r.data.providers);
          setError("");
        } else setError("분석 API 연결 실패");
      });
      void api.resource("/api/v1/dashboard/data-status").then((r) => {
        if (r.ok) setRuntime(r.data);
      });
    };
    load();
    const timer = setInterval(load, 30000);
    return () => clearInterval(timer);
  }, []);
  return (
    <div className="workspace">
      <header className="page-heading">
        <div>
          <h1>데이터 상태</h1>
          <p>
            최근 수집 성공과 원본 관측 신선도는 별개입니다. 실제 계약 시세·CME
            옵션은 권한 미연결입니다.
          </p>
        </div>
      </header>
      {error && <p role="alert">{error}</p>}
      <section className="panel">
        <h2>자동화 범위 감사</h2>
        <p>
          자동화 가능한 운영 데이터·파생 분석은 자동 갱신합니다. 동결 검증
          연구와 실제 CME 권한 데이터는 별도 상태로 유지합니다.
        </p>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                {["구성요소", "상태", "자동 주기", "데이터 역할", "설명"].map(
                  (x) => <th key={x}>{x}</th>,
                )}
              </tr>
            </thead>
            <tbody>
              {(runtime?.automation_audit?.rows ?? []).map((row: any) => (
                <tr key={row.component}>
                  <th>{ko(row.component)}</th>
                  <td><Badge value={row.status} /></td>
                  <td>
                    {row.cadence_seconds
                      ? `${row.cadence_seconds / 60}분`
                      : row.status === "AUTO_DERIVED"
                        ? "요청 시 최신 입력으로 재계산"
                        : "—"}
                  </td>
                  <td>{ko(row.data_role)}</td>
                  <td>{row.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="panel">
        <h2>스케줄러 작업 · 정식 자동화 상태</h2>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                {["작업", "분류", "주기", "최근 시도", "최근 성공", "다음 실행", "상태 / 신선도", "마지막 정상값", "범위"].map((x) => <th key={x}>{x}</th>)}
              </tr>
            </thead>
            <tbody>
              {(runtime?.automation_contract?.jobs ?? []).map((job: any) => (
                <tr key={job.provider_job_id}>
                  <th>{job.provider_job_id}</th>
                  <td><Badge value={job.classification} /></td>
                  <td>{job.cadence_seconds / 60}분</td>
                  <td>{job.last_attempt ?? "시도 기록 없음"}</td>
                  <td>{job.last_successful_update ?? "성공 기록 없음"}</td>
                  <td>{job.next_run ?? "대기"}</td>
                  <td><Badge value={job.latest_status} /><small>{ko(job.freshness_status)}{job.latest_error_type ? ` · ${job.latest_error_type}` : ""}</small></td>
                  <td>{job.retained_last_good ? "보존됨" : "—"}</td>
                  <td>{job.dataset_component_scope}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="panel">
        <h2>공급자 상태</h2>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                {[
                  "공급자",
                  "분류",
                  "설정",
                  "연결",
                  "최근 성공 수집",
                  "수집 신선도",
                  "권한",
                  "영향 모듈",
                  "안전한 오류 안내",
                ].map((x) => (
                  <th key={x}>{x}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {providers.map((p) => (
                <tr key={p.provider_id}>
                  <th>{p.provider_name}</th>
                  <td>{p.configured ? "설정됨" : "미설정"}</td>
                  <td>{ko(p.connection_status)}</td>
                  <td>{p.last_success ?? "성공 기록 없음"}</td>
                  <td>{ko(p.freshness_status)}</td>
                  <td>
                    {p.entitled === null
                      ? "미확인"
                      : p.entitled
                        ? "확인"
                        : "권한 필요"}
                  </td>
                  <td>{p.affected_components.map(ko).join(" · ")}</td>
                  <td>{p.error_message_safe ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="panel">
        <h2>미래 일정 · 실적 · 정책 공식 소스</h2>
        <p>
          한 소스 실패 시 나머지 검증 자료는 유지합니다. 공식 날짜와 시각이 없는
          항목은 생성하지 않습니다.
        </p>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                {[
                  "공급자",
                  "설정",
                  "연결 / 신선도",
                  "최근 성공",
                  "확인된 일정 수",
                  "수집 방식 / 스냅샷",
                  "다음 확인",
                  "안내",
                ].map((x) => (
                  <th key={x}>{x}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(runtime?.calendar_sources ?? []).map((s: any) => (
                <tr key={s.source_id}>
                  <th>{s.provider}</th>
                  <td><Badge value={s.classification ?? "AUTO"} /></td>
                  <td>{s.configured ? "설정됨" : "미설정"}</td>
                  <td>
                    <Badge value={s.status} />
                    <small>{ko(s.freshness_status)}</small>
                  </td>
                  <td>{s.last_successful_update ?? "성공 기록 없음"}</td>
                  <td>{s.event_count ?? 0}</td>
                  <td>
                    {ko(s.fallback_mode ?? s.schedule_delivery_mode ?? "LIVE_OFFICIAL_SOURCE")}
                    <small>{s.snapshot_verified_at ? `검증 ${s.snapshot_verified_at} · ${s.snapshot_age_days ?? "?"}일` : s.live_access_status ?? "ACCESS_OK"}</small>
                  </td>
                  <td>
                    {s.next_retry_at ?? "미확인"}
                    <small>
                      {s.update_cadence_seconds
                        ? `${s.update_cadence_seconds / 3600}시간 주기`
                        : ""}
                    </small>
                  </td>
                  <td>{s.error_message_safe ?? "확인된 범위만 제공"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="panel">
        <h2>계열별 갱신 · 보조 달러지수 포함</h2>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                {[
                  "계열 / 공급자",
                  "최근 시도",
                  "연결",
                  "마지막 성공",
                  "원본 관측 날짜",
                  "수신 시각",
                  "다음 확인",
                  "오류",
                ].map((x) => (
                  <th key={x}>{x}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(runtime?.provider_attempts ?? []).map((p: any) => (
                <tr key={`${p.provider}-${p.dataset_id}`}>
                  <th title={p.dataset_id}>
                    {ko(p.dataset_id)}
                    <small>
                      {p.provider === "yahoo" ? "Yahoo 보조 EOD" : p.provider}
                    </small>
                  </th>
                  <td>{p.last_attempt}</td>
                  <td>
                    <Badge value={p.status} />
                  </td>
                  <td>{p.last_successful_update ?? "없음"}</td>
                  <td>{p.source_timestamp ?? "미확인"}</td>
                  <td>{p.received_at ?? "미확인"}</td>
                  <td>{p.next_retry_at}</td>
                  <td>{p.error_message_safe ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <details className="panel">
        <summary>전체 원본 상태 · 연구 출처</summary>
        <Evidence value={runtime} />
      </details>
      <section className="panel">
        <h2>상태 내보내기</h2>
        <ExportBar
          name="data-model-status"
          payload={{
            asOf: new Date().toISOString(),
            providers,
            runtime,
            exactFuturesQuoteProvider: "UNAVAILABLE",
            futuresOptionsProvider: "ENTITLEMENT_REQUIRED",
          }}
          rows={providers}
        />
      </section>
    </div>
  );
}
