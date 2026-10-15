"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Evidence } from "./evidence";

const labels: Record<string,string> = {
  DESCRIPTIVE_CONTEXT_AVAILABLE:"설명적 분석 가능",INSUFFICIENT_CORE_INPUTS:"핵심 자료 부족 · 시장 판단 보류",
  UNKNOWN_COVERAGE:"뉴스 수신 범위 미확인",CURRENT_PUBLIC_AUXILIARY:"공개 뉴스 보조 수신",
  CURRENT_AUXILIARY:"최신 보조 자료",UNAVAILABLE_OR_STALE:"누락 또는 오래된 자료",
  UNKNOWN_INCOMPLETE_COVERAGE:"일정 범위 불완전 · 위험 해소 판단 불가",HIGH_EVENT_WINDOW:"중요 발표 전후 24시간",
};
export function Axis1Summary({data}:{data:any}) {
  return <>
    <p><b>{labels[data.status]??data.status}</b> · 계산 {data.computed_at}</p>
    <p>운영 분석 v1 · 동결 Part 6B/C 연구와 별도 · 예측 확률 미제공 · 주문 비활성</p>
    <div className="table-scroll"><table><thead><tr><th>자산</th><th>상태</th><th>완료 일봉 관측시각</th><th>20세션 변화 · 보조</th></tr></thead><tbody>
      {(data.markets??[]).map((r:any)=><tr key={r.asset}><th>{r.asset}</th><td>{labels[r.status]??r.status}</td><td>{r.observed_at??"확인 불가"}</td><td>{typeof r.momentum_20_sessions==="number"?`${(100*r.momentum_20_sessions).toFixed(2)}%`:"—"}</td></tr>)}
    </tbody></table></div>
    <p>Yahoo 연속선물·지수 보조 자료 · 실제 CME NQ/MNQ 계약 시세·거래량 아님 · 당일 미완성 일봉 제외</p>
    <h4>후보 모델 검증</h4>
    <p>{data.validation?.adopted?"검증 보고서 확인 필요":"새 예측 모델 미채택"} · {(data.validation?.rejection_reasons??[]).join(" / ")}</p>
    <p>발표일 다음 UTC 날짜부터 입력 사용 · 워크포워드 후 별도 홀드아웃 · 예측 오차 비교이며 매매 수익률 아님</p>
    <h4>경제지표·뉴스 이벤트 위험</h4>
    <p>{labels[data.event_risk?.status]??data.event_risk?.status} · {labels[data.news?.status]??data.news?.status}</p>
    {(data.event_risk?.events??[]).map((e:any)=><p key={e.event_id}>{e.title_ko} · {e.scheduled_at}</p>)}
    {(data.news?.events??[]).slice(0,8).map((e:any)=><p key={e.event_id}>{e.published_at} · {e.source} · {e.text}<small>규칙 기반 중요도·자산 연결 · 방향 예측 확률 아님</small></p>)}
    <details><summary>관측·발표·수집시각 / 공급자 / 모델 검증 증거</summary><Evidence value={{macro:data.macro,rates:data.rates_liquidity_credit,fundamentals:data.fundamentals_context,calendar:data.event_risk,news:data.news?.sources,validation:data.validation,limitations:data.limitations}}/></details>
  </>;
}
export function Axis1Workspace({asset="NQ",showAnalysis=true}:{asset?:string;showAnalysis?:boolean}) {
  const [data,setData]=useState<any>(null),[catalog,setCatalog]=useState<any[]>([]),[detail,setDetail]=useState<any>(null),[error,setError]=useState("");
  useEffect(()=>{
    let active=true;
    setData(null);setCatalog([]);setDetail(null);setError("");
    const load=async()=>{
      const results=await Promise.all([showAnalysis?api.resource("/api/v1/axis1/nq"):Promise.resolve(null),api.resource(`/api/v1/axis1/evidence?asset=${encodeURIComponent(asset)}`)]);
      if(!active)return;
      if(results[0]?.ok)setData(results[0].data);
      if(results[1]?.ok)setCatalog(results[1].data.files??[]);
      setError(results.some(r=>r&&!r.ok)?"1축 분석 API 확인 실패 · 최신 상태를 확인할 수 없습니다.":"");
    };
    void load();const timer=window.setInterval(()=>void load(),60000);
    return()=>{active=false;window.clearInterval(timer);};
  },[asset,showAnalysis]);
  const open=async(id:string)=>{setDetail(null);const r=await api.resource(`/api/v1/axis1/evidence/${id}`);if(r.ok)setDetail(r.data);else setError("원본 증거 조회 실패");};
  return <section aria-label="1축 운영 분석과 원본 증거" className="panel">
    <h3>1축 · {asset} 운영 분석 / 원본 연구</h3>
    {error&&<p role="alert">{error}</p>}
    {showAnalysis&&(data?<Axis1Summary data={data}/>:<p>운영 분석 확인 중 · 시장 판단 보류</p>)}
    <details><summary>팀원 원본 연구 · 버전 고정 {catalog.length}개 파일</summary>
      <p>원본 커밋·Git blob 검증 · 저장된 연구이며 현재 추론·매매 신호가 아닙니다. 분석 코드와 전략 문서는 자동 실행하지 않습니다.</p>
      <div className="table-scroll" style={{maxHeight:320,overflow:"auto"}}><table><thead><tr><th>원본 파일</th><th>커밋</th><th>증거</th></tr></thead><tbody>{catalog.map(r=><tr key={r.path}><td>{r.original_path}</td><td>{r.source_commit.slice(0,10)}</td><td><button onClick={()=>void open(r.evidence_id)}>내용 보기</button> <a href={r.source_url} target="_blank" rel="noreferrer">원본</a></td></tr>)}</tbody></table></div>
      {detail&&<div><p>{detail.original_path} · {detail.status}</p>{detail.content?.rows?<div className="table-scroll" style={{maxHeight:360,overflow:"auto"}}><table><thead><tr>{detail.content.columns.map((c:string)=><th key={c}>{c}</th>)}</tr></thead><tbody>{detail.content.rows.map((r:any,i:number)=><tr key={i}>{detail.content.columns.map((c:string)=><td key={c}>{r[c]}</td>)}</tr>)}</tbody></table><p>전체 {detail.content.total_rows}행 중 처음 {detail.content.rows.length}행</p></div>:<pre style={{whiteSpace:"pre-wrap",maxHeight:360,overflow:"auto"}}>{detail.content?.text??"원본 링크에서 확인"}</pre>}</div>}
    </details>
  </section>;
}
