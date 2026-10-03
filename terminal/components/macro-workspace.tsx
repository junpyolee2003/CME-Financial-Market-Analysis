"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { MacroOverview } from "@/lib/contracts";

const FALLBACK_BLOCKS=["성장","물가","고용","금리","금융여건","시장위험"].map((label,i)=>({id:String(i),label_ko:label,state:"API 연결 대기"}));

export function MacroWorkspace(){
  const [overview,setOverview]=useState<MacroOverview|null>(null);
  const [degraded,setDegraded]=useState(false);
  useEffect(()=>{void api.macroOverview().then(r=>{if(r.ok)setOverview(r.data);else setDegraded(true);});},[]);
  const regime=overview?.regime;
  const blocks=overview?.blocks??FALLBACK_BLOCKS;
  return <div className="workspace macro-workspace">
    <section className="hero panel accent-panel" data-testid="macro-hero">
      <div><span className="eyebrow">현재 매크로 레짐</span><h1>{regime?.final_regime??"동결 데이터 연결 대기"}</h1><p>{overview?.explanation.summary_ko??"Python 분석 API가 동결 기준선을 읽어 제공하며, 화면 시작 시 모델을 재산출하지 않습니다."}</p></div>
      <div className="hero-metrics">
        <Metric label="통계 레짐" value={regime?.statistical_regime??"—"}/><Metric label="경제 레짐" value={regime?.economic_regime??"—"}/>
        <Metric label="위험 오버레이" value={regime?.risk_overlay??"—"}/><Metric label="근거 상태" value={regime?.evidence_state??"—"}/>
        <Metric label="유효일" value={regime?.effective_date?.slice(0,10)??"—"}/><Metric label="신선도" value={regime?.freshness_label_ko??(degraded?"공급자 연결 끊김":"—")}/>
      </div>
    </section>
    <section className="block-grid" data-testid="macro-blocks">{blocks.map(b=><article className="panel state-card" key={b.id}><span>{b.label_ko}</span><strong>{b.state}</strong><small>근거 계열과 출처 확인</small></article>)}</section>
    <section className="two-column">
      <article className="panel"><SectionTitle title="금리·수익률곡선" meta="FRED · 최신 공식 발표 기준"/><div className="chart-placeholder"><div className="chart-line"/><span>계열 선택 · 비교 · 정규화 · 레짐 오버레이 계약 준비</span></div></article>
      <article className="panel"><SectionTitle title="신용·변동성" meta="출처와 지연 상태 분리"/><div className="metric-list"><span>하이일드 OAS <b>—</b></span><span>VIX <b>—</b></span><span>MOVE <b>권한 상태 확인</b></span></div></article>
    </section>
    <section className="two-column">
      <article className="panel"><SectionTitle title="매크로 → 자산 영향" meta="인과 주장 아님"/>{(overview?.transmission??[]).map(x=><div className="transmission" key={`${x.driver}-${x.affected_asset}`}><b>{x.driver}</b><span>→</span><strong>{x.affected_asset}</strong><p>{x.mechanism_description_ko}</p></div>)}{!overview&&<Empty text="분석 API 연결 후 설명 계약을 표시합니다."/>}</article>
      <article className="panel"><SectionTitle title="실시간 시장 이벤트 / 상태" meta="선택적 공급자"/><Empty text="실시간 뉴스 · 공급자 미연결"/><p className="safe-note">뉴스 방향 분류는 라우팅과 설명에만 사용하며 검증된 모델 가중치에 포함하지 않습니다.</p></article>
    </section>
  </div>;
}

function Metric({label,value}:{label:string;value:string}){return <div><span>{label}</span><b>{value}</b></div>}
export function SectionTitle({title,meta}:{title:string;meta:string}){return <header className="section-title"><h2>{title}</h2><span>{meta}</span></header>}
export function Empty({text}:{text:string}){return <div className="empty-state"><b>—</b><span>{text}</span></div>}
