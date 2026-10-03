"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { PRIMARY_WORKSPACES, TOP_ASSETS, TOP_MACRO } from "@/config/navigation";

export function TerminalShell({children,active}:{children:ReactNode;active:string}) {
  const [apiState,setApiState]=useState("연결 확인 중");
  useEffect(()=>{ const load=()=>void api.systemStatus().then(r=>setApiState(r.ok?"일부 공급자 대기":"분석 API 연결 끊김"));load();const timer=setInterval(load,15_000);return()=>clearInterval(timer); },[]);
  return <div className="terminal-shell">
    <header className="topbar">
      <div className="brand"><span className="brand-mark">CME</span><div><strong>멀티에셋 터미널</strong><small>Research · Forecast infrastructure</small></div></div>
      <div className="ticker-strip" aria-label="시장 상태">
        {[...TOP_ASSETS,...TOP_MACRO].map(symbol=><div className="ticker" key={symbol}><b>{symbol}</b><span>—</span><small>공급자 미연결</small></div>)}
      </div>
      <div className="system-pills"><span>현재 레짐 <b>동결 기준</b></span><span>다음 주요 이벤트 <b>통합 예정</b></span><Link href="/status">데이터 상태 <b>{apiState}</b></Link></div>
    </header>
    <nav className="primary-nav" aria-label="주요 작업공간">
      {PRIMARY_WORKSPACES.map(item=><Link className={active===item.id?"active":""} href={item.href} key={item.id}>{item.label}</Link>)}
      <div className="nav-spacer"/><span>실시간 이벤트</span><span>알림</span><span>관심상품</span><Link href="/status">데이터 상태</Link><span>설정</span>
    </nav>
    <main>{children}</main>
    <footer><span>실제 계약·옵션 공급자가 없으면 값은 표시하지 않습니다.</span><span>한국 표준시 · API v1</span></footer>
  </div>;
}
