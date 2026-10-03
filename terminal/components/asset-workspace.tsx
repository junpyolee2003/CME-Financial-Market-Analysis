"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Asset } from "@/lib/contracts";
import { ASSET_FALLBACKS } from "@/config/navigation";
import { Empty, SectionTitle } from "./macro-workspace";

type AssetTab={asset_id:string;display_name_ko:string;micro_symbol:string};
const fallback:AssetTab[]=ASSET_FALLBACKS.map(([asset_id,display_name_ko,micro_symbol])=>({asset_id,display_name_ko,micro_symbol}));
const analysisTabs=["종합","펀더멘털","기술적 분석","선물곡선·포지셔닝","옵션","교차자산","역사적 근거","시나리오","월별 전망","투자전략"];

export function AssetWorkspace(){
 const [assets,setAssets]=useState<AssetTab[]>(fallback); const [selected,setSelected]=useState("NQ");
 useEffect(()=>{void api.assets().then(r=>{if(r.ok)setAssets(r.data as Asset[]);});},[]);
 const asset=assets.find(a=>a.asset_id===selected)??assets[0];
 return <div className="workspace asset-workspace">
  <header className="page-heading"><div><span className="eyebrow">상품 분석 · 공통 셸</span><h1>{asset.display_name_ko}</h1><p>{asset.asset_id} / {asset.micro_symbol} · 실제 현재 계약 공급자 미연결</p></div><span className="status warning">공급자 필요</span></header>
  <div className="asset-selector" aria-label="상품 선택">{assets.map(a=><button className={selected===a.asset_id?"active":""} onClick={()=>setSelected(a.asset_id)} key={a.asset_id}><b>{a.asset_id}</b><span>{a.display_name_ko}</span><small>{a.micro_symbol}</small></button>)}</div>
  <section className="panel asset-header"><div><span>실제 계약</span><strong>—</strong><small>현재 실제 계약 시세 공급자 미연결</small></div><div><span>보조 연구계열</span><strong>{asset.asset_id}=F</strong><small>보조 데이터 · 현재 시세 아님</small></div><div><span>신선도</span><strong>데이터 없음</strong><small>실시간으로 간주하지 않음</small></div></section>
  <section className="panel"><SectionTitle title="실시간 차트" meta="차트 계약 준비 · 실제 봉 미연결"/><div className="chart-placeholder tall"><span>OHLC를 만들거나 보간하지 않습니다.</span></div></section>
  <div className="analysis-tabs">{analysisTabs.map(x=><span key={x}>{x}</span>)}</div>
  <section className="asset-sections">
   <article className="panel"><SectionTitle title="현재 상태" meta="운영 상태"/><Empty text="데이터 공급자 필요"/></article>
   <article className="panel options-panel" data-testid="options-empty"><SectionTitle title="Futures Options" meta={`${asset.asset_id} futures options`}/><h3>현재 옵션 체인: <span>권한 필요</span></h3><div className="provider-row"><span>CQG</span><b>entitlement pending</b></div><div className="provider-row"><span>CME</span><b>license pending</b></div><p>향후: ATM IV · 25Δ Skew · Put/Call Volume/OI · Expected Move · strike concentration</p><div className="classification"><span>관측값 OBSERVED</span><span>파생값 DERIVED</span><span>가정 의존 ASSUMPTION_DEPENDENT</span></div><p className="safe-note">Call/Put Wall 후보는 보장된 저항·지지가 아니며 Max Pain은 보조 설명으로만 취급합니다.</p></article>
   <article className="panel"><SectionTitle title="시나리오 · 월별 전망" meta="검증 전"/><Empty text="Part 6 검증 대기"/></article>
   <article className="panel"><SectionTitle title="투자전략" meta="판단 생성 안 함"/><Empty text="Part 7 통합 예정"/></article>
  </section>
 </div>;
}
