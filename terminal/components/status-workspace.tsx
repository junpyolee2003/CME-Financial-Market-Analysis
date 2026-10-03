"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Provider } from "@/lib/contracts";
import { SectionTitle } from "./macro-workspace";

const fallback:Provider[]=[
 {provider_id:"cqg",provider_name:"CQG",category:"MARKET_AND_OPTIONS",configured:false,connection_status:"ENTITLEMENT_REQUIRED",freshness_status:"ENTITLEMENT_REQUIRED",degraded_mode:true,affected_components:["NQ 실제계약","선물옵션"]},
 {provider_id:"fred",provider_name:"FRED / ALFRED",category:"MACRO",configured:false,connection_status:"NOT_CONFIGURED",freshness_status:"UNAVAILABLE",degraded_mode:true,affected_components:["미국 10년물","매크로 갱신"]},
 {provider_id:"telegram",provider_name:"Telegram MTProto",category:"NEWS",configured:false,connection_status:"NOT_CONFIGURED",freshness_status:"UNAVAILABLE",degraded_mode:true,affected_components:["실시간 뉴스"]},
];
const labels:Record<string,string>={ENTITLEMENT_REQUIRED:"권한 필요",LICENSE_REQUIRED:"라이선스 필요",UNAVAILABLE:"공급자 미연결",CURRENT_SCHEDULED:"최신 공식 발표 기준",AUXILIARY:"보조 데이터",STALE:"오래된 데이터",PROVIDER_ERROR:"공급자 오류",DELAYED:"지연",EOD:"장 마감 기준",REALTIME_ENTITLED:"실시간"};

export function StatusWorkspace(){const [providers,setProviders]=useState(fallback);useEffect(()=>{const load=()=>void api.providers().then(r=>{if(r.ok)setProviders(r.data);});load();const timer=setInterval(load,15_000);return()=>clearInterval(timer);},[]);return <div className="workspace">
 <header className="page-heading"><div><span className="eyebrow">운영 상태</span><h1>데이터 상태</h1><p>오류는 해당 모듈에만 적용되며 전체 터미널은 계속 동작합니다.</p></div></header>
 <section className="panel"><SectionTitle title="공급자 상태" meta="비밀값 미노출"/><div className="health-table"><div className="health-head"><span>구성요소</span><span>공급자</span><span>마지막 업데이트</span><span>신선도·권한</span><span>상태</span></div>{providers.flatMap(p=>p.affected_components.map(component=><div key={`${p.provider_id}-${component}`}><b>{component}</b><span>{p.provider_name}</span><span>—</span><span>{labels[p.freshness_status]??p.freshness_status}</span><span className={p.degraded_mode?"bad":"good"}>{p.connection_status}</span></div>))}</div></section>
 </div>}
