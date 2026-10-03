"use client";

import { useEffect, useState } from "react";
import { API_BASE_URL, api } from "@/lib/api";
import type { Asset } from "@/lib/contracts";
import { ASSET_FALLBACKS } from "@/config/navigation";
import { Empty, SectionTitle } from "./macro-workspace";
import { InteractiveChart, type ChartBar } from "./interactive-chart";

type AssetTab={asset_id:string;display_name_ko:string;micro_symbol:string};
type Block={status:string;historical_or_current:string;freshness_status:string;automatic_update_status:string;payload?:Record<string,unknown>|null;limitations?:string[]};
type State={asset_id:string;current_state:Block;macro:Block;fundamentals:Block;technical:Block;curve:Block;positioning:Block;options:Block;cross_asset:Block;historical_evidence:Block;events:Block;scenario_inputs:Block;monthly_outlook:Block;strategy:Block;overall_data_status:string};
const fallback:AssetTab[]=ASSET_FALLBACKS.map(([asset_id,display_name_ko,micro_symbol])=>({asset_id,display_name_ko,micro_symbol}));
const analysisTabs=["종합","펀더멘털","기술적 분석","선물곡선·포지셔닝","옵션","교차자산","역사적 근거","시나리오","월별 전망","투자전략"];
const emphasis:Record<string,string[]>={NQ:["금리·실질금리","유동성·신용","VIX/VXN","실적·펀더멘털"],GC:["실질금리","DXY","인플레이션","CFTC"],SI:["Gold 연계","실질금리·DXY","Copper","산업·성장"],CL:["EIA 재고 복합","생산·정제가동률","CFTC","OPEC·뉴스"],NG:["저장","생산·LNG","날씨 HDD/CDD","계절성·CFTC"]};

function StatusCard({title,block}:{title:string;block?:Block}){return <article className="panel component-card"><SectionTitle title={title} meta={block?.historical_or_current??"상태 로딩"}/><strong>{block?.status??"명시적 상태 확인 중"}</strong><p>{block?.freshness_status??"UNAVAILABLE"} · {block?.automatic_update_status??"NOT_PROBED"}</p>{block?.limitations?.slice(0,1).map(x=><small key={x}>{x}</small>)}</article>}

export function AssetWorkspace(){
 const [assets,setAssets]=useState<AssetTab[]>(fallback); const [selected,setSelected]=useState("NQ"); const [state,setState]=useState<State|null>(null); const [bars,setBars]=useState<ChartBar[]>([]);
 useEffect(()=>{void api.assets().then(r=>{if(r.ok)setAssets(r.data as Asset[]);});},[]);
 useEffect(()=>{const load=()=>{void api.assetState(selected).then(r=>{if(r.ok)setState(r.data as State);});};setState(null);load();void api.chart(`${selected}_CONTINUOUS_RESEARCH`).then(r=>{if(r.ok)setBars((r.data as {bars?:ChartBar[]}).bars??[]);});
  const stream=new EventSource(`${API_BASE_URL}/api/v1/events/stream`);stream.addEventListener("provider_status",load);return()=>stream.close();},[selected]);
 const asset=assets.find(a=>a.asset_id===selected)??assets[0];
 return <div className="workspace asset-workspace">
  <header className="page-heading"><div><span className="eyebrow">상품 분석 · 통합 자산 상태</span><h1>{asset.display_name_ko}</h1><p>{asset.asset_id} / {asset.micro_symbol} · 현재 상태와 역사적 근거를 엄격히 분리합니다.</p></div><span className="status warning">{state?.overall_data_status??"부분 가용"}</span></header>
  <div className="asset-selector" aria-label="상품 선택">{assets.map(a=><button className={selected===a.asset_id?"active":""} onClick={()=>setSelected(a.asset_id)} key={a.asset_id}><b>{a.asset_id}</b><span>{a.display_name_ko}</span><small>{a.micro_symbol}</small></button>)}</div>
  <section className="panel asset-header"><div><span>실제 계약</span><strong>—</strong><small>현재 실제 계약 시세 공급자 미연결</small></div><div><span>보조 연구계열</span><strong>{asset.asset_id}=F</strong><small>보조 연속선물 · 현재 시세 아님</small></div><div><span>데이터 상태</span><strong>{state?.overall_data_status??"UNAVAILABLE"}</strong><small>성공 수집 전 신선도 주장 안 함</small></div></section>
  <section className="driver-strip">{emphasis[selected].map(item=><span key={item}>{item}</span>)}</section>
  <section className="panel"><SectionTitle title="인터랙티브 보조 연구 차트" meta="lightweight-charts Apache-2.0 · 실제 라이브 아님"/><InteractiveChart bars={bars}/></section>
  <div className="analysis-tabs">{analysisTabs.map(x=><button key={x}>{x}</button>)}</div>
  <section className="component-grid"><StatusCard title="현재 상태" block={state?.current_state}/><StatusCard title="매크로" block={state?.macro}/><StatusCard title="펀더멘털" block={state?.fundamentals}/><StatusCard title="기술적 분석" block={state?.technical}/><StatusCard title="선물곡선" block={state?.curve}/><StatusCard title="포지셔닝" block={state?.positioning}/><StatusCard title="교차자산" block={state?.cross_asset}/><StatusCard title="이벤트" block={state?.events}/></section>
  <section className="asset-sections">
   <article className="panel options-panel" data-testid="options-empty"><SectionTitle title="Futures Options" meta={`${asset.asset_id} futures options`}/><h3>현재 옵션 체인: <span>권한 필요 / 라이선스 필요</span></h3><p>ATM IV · 25Δ Skew · Put/Call · Expected Move · IV term · strike OI/volume</p><p>Call Wall 후보 · Put Wall 후보 · Max Pain · Gamma concentration</p><div className="classification"><span>관측값 OBSERVED</span><span>파생값 DERIVED</span><span>가정 의존 ASSUMPTION_DEPENDENT</span></div><p className="safe-note">ETF 옵션 대체 금지. 체인 부재 시 어떤 옵션 지표도 계산하지 않습니다.</p></article>
   <article className="panel"><SectionTitle title="역사적 근거" meta="현재 상태와 분리"/><h3>{state?.historical_evidence.status??"READY_HISTORICAL"}</h3><p>기간 · 표본 · horizon · effect · p · q · FDR · 안정성 · 롤 민감도를 원본 한계와 함께 제공합니다.</p><p>NQ Part 3/4 global FDR 유의 결과: 0</p></article>
   <article className="panel"><SectionTitle title="Bull / Base / Bear 시나리오" meta="SCHEMA_READY_VALIDATION_PENDING"/><div className="scenario-cards"><span>Bull —</span><span>Base —</span><span>Bear —</span></div><Empty text="Part 6 검증 대기 · 숫자 확률 없음"/></article>
   <article className="panel"><SectionTitle title="월별 전망" meta="미보정"/><Empty text="Part 6 검증 대기 · 기대수익률/기대가격 없음"/></article>
   <article className="panel"><SectionTitle title="투자전략" meta="판단 생성 안 함"/><Empty text="Part 7 통합 예정 · 진입/손절/목표/포지션 없음"/></article>
  </section>
 </div>;
}
