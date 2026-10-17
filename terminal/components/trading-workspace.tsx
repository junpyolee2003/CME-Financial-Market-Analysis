'use client';
import {useEffect,useState} from 'react';
import {api,API_BASE_URL} from '@/lib/api';
import {blockedTradingStatus,equityPath,tradingStatusSchema,type TradingStatus} from '@/lib/trading';
import {R1Panel} from './r1-panel';
import {W2Panel} from './w2-panel';
import {CoreMLPanel} from './core-ml-panel';
import {BPlusPanel} from './bplus-panel';
import {InteractiveChart} from './interactive-chart';
const labels:Record<string,string>={DEVELOPMENT_ONLY:'개발 전용',FAKE_PAPER:'가상 체결',NOT_STARTED:'미실행',HALTED:'중지',
 REPLAY_OR_WAITING:'재생 또는 대기',STATE_ERROR:'상태 오류',NOT_VALIDATED:'검증 미완료',
 PREOPEN_ORDER_EMBARGO:'대회 개막 전 주문 금지',NO_APPROVED_RELEASE:'승인된 전략 없음',
 USER_APPROVAL_REQUIRED:'별도 사용자 승인 필요',CME_REALTIME_UNVERIFIED:'CME 실시간 시세 미확인'};
const text=(s:string)=>labels[s]??s;
const money=(n?:number)=>n===undefined?'—':n.toLocaleString('en-US',{style:'currency',currency:'USD'});
const pct=(n?:number)=>n===undefined?'—':`${(n*100).toFixed(3)}%`;
export function TradingWorkspace({initial=blockedTradingStatus}:{initial?:TradingStatus}) {
 const [state,setState]=useState(initial),[connected,setConnected]=useState(false),[error,setError]=useState(''),
 [token,setToken]=useState(''),[macro,setMacro]=useState<any>(null);
 useEffect(()=>{
  let active=true;
  const load=async()=>{
   const r=await api.resource('/api/v1/trading/status');if(!active)return;
   if(r.ok){const parsed=tradingStatusSchema.safeParse(r.data);if(parsed.success){setState(parsed.data);setConnected(true);setError('');return;}}
   setConnected(false);setError('관제 API 연결 또는 응답 검증 실패 · 마지막 조회값은 실시간 상태가 아닙니다.');
  };
  void load();void api.resource('/api/v1/macro/operational-regime').then(r=>{if(active&&r.ok)setMacro(r.data);});
  const timer=setInterval(()=>void load(),10000);return()=>{active=false;clearInterval(timer);};
 },[]);
 const stop=async()=>{
  try{const r=await fetch(`${API_BASE_URL}/api/v1/trading/control/halt`,{method:'POST',headers:{Authorization:`Bearer ${token}`}});
   if(!r.ok)throw new Error();setToken('');const next=await api.resource('/api/v1/trading/status');if(next.ok)setState(tradingStatusSchema.parse(next.data));
  }catch{setError('가상 실행 중지 실패 · 서버의 제어 토큰과 연결 상태를 확인하세요.');}
 };
 const d=state.decision,bars=state.equity_curve.filter(r=>r.bar).map(r=>({event_time:r.at_utc,...r.bar!}));
 return <div className="workspace">
  <header className="page-heading"><div><h1>MNQ 자동매매 관제센터</h1><p>개발·백테스트·가상 체결 전용 · 증권사 주문 비활성화</p></div>
   <span>{connected?'관제 API 연결':'관제 API 미연결'} · {text(state.status)}</span></header>
  {error&&<p role="alert">{error}</p>}
  <W2Panel/>
  <R1Panel/>
  <CoreMLPanel/>
  <BPlusPanel/>
  <section className="panel"><h2>실행 경계</h2><p>10월 19일 이후에도 자동으로 매매를 시작하지 않습니다. 대회 권한과 검증 완료 후 별도 승인이 필요합니다.</p>
   <p>현재 모드: {text(state.mode)} · 전략 성과: {text(state.research_status)}</p><ul>{state.blockers.map(b=><li key={b}>{text(b)}</li>)}</ul></section>
  <section className="panel"><h2>가상 성과 · 미실현손익 포함</h2><div className="metric-grid">
   <p>자산 {money(state.equity_usd)}</p><p>누적수익률 {pct(state.return_fraction)}</p><p>최대낙폭 {pct(state.mdd_fraction)}</p><p>미실현손익 {money(state.unrealized_pnl_usd)}</p></div>
   {state.equity_curve.length>1?<svg viewBox="0 0 900 180" role="img" aria-label="가상 자산곡선" style={{width:'100%',height:180}}>
    <path d={equityPath(state.equity_curve)} fill="none" stroke="#7478ff" strokeWidth="2"/></svg>:<p>가상 실행 기록이 없습니다.</p>}</section>
  <section className="panel"><h2>MNQ 계약 차트</h2><p>CME 실시간 피드 미검증 · 아래 봉은 입력 파일의 가상 재생 기록입니다. 마지막 봉: {state.last_bar_at_utc??'없음'}</p>
   {bars.length?<InteractiveChart bars={bars} datasetId="MNQ-PAPER-REPLAY" interval="5m" availableIntervals={['5m']} source="가상 재생 입력 · 실제 실시간 시세 아님"/>:<p>실제 계약 시세 연결 전입니다.</p>}</section>
  <section className="panel"><h2>전략 판단과 매크로</h2><p>선택 전략: {d?.strategy?.approved_revision?d.strategy.strategy_id:'NO_TRADE'} · 버전: {d?.strategy?.revision??'미승인'}</p>
   <p>연구 후보: {d?.strategy?.strategy_id??'없음'} · 후보 판단: {d?.signal?.side??'FLAT'} · 사유: {d?.signal?.reason_code??'검증된 운용 전략 없음'}</p>
   <p>레짐: {state.macro_context.regime_label??'미확인'} · 이벤트: {state.macro_context.event_gate_status}</p>
   <p>기존 중장기 매크로 분석: {macro?.status??'조회 대기'} · 분봉 예측에 직접 사용하지 않습니다.</p>
   <p>연구 후보: 기준 돌파 · EMA 추세 · 평균회귀 · 변동성 돌파 · Ridge · 로지스틱 · 부스팅. 검증 및 승인 전에는 연구 전용입니다.</p></section>
  <section className="panel"><h2>포지션과 미체결 주문</h2><p>{state.position?`${state.position.contract} ${state.position.side} ${state.position.quantity}계약`:'가상 포지션 없음'}</p>
   {state.position&&<p>손절 {String(state.position.stop_price)} · 익절 {String(state.position.target_price)} · 보호주문 {state.position.protective_oco_active?'가상 OCO 활성':'누락'}</p>}
   <div className="table-scroll"><table><thead><tr><th>주문</th><th>계약</th><th>방향</th><th>상태</th></tr></thead><tbody>
    {state.orders.map(o=><tr key={String(o.id)}><td>{String(o.id)}</td><td>{String(o.contract)}</td><td>{String(o.side)}</td><td>{String(o.status)}</td></tr>)}
   </tbody></table></div></section>
  <section className="panel"><h2>가상 실행 비상정지</h2><p>진입을 중지하고 가상 미체결 주문을 취소합니다. 기존 가상 보호주문은 유지합니다.</p>
   <label>관제 제어 토큰 <input type="password" autoComplete="off" value={token} onChange={e=>setToken(e.target.value)}/></label>
   <button type="button" disabled={!connected||token.length<32} onClick={()=>void stop()}>가상 실행 중지</button>{state.halt_reason&&<p>{state.halt_reason}</p>}</section>
  <section className="panel"><h2>판단·체결·오류 일지</h2><div className="table-scroll"><table><thead><tr><th>시간 UTC</th><th>종류</th><th>사유</th></tr></thead><tbody>
   {state.events.map(e=><tr key={String(e.seq)}><td>{String(e.at_utc)}</td><td>{String(e.kind)}</td><td>{String(e.reason??'—')}</td></tr>)}
  </tbody></table></div></section>
 </div>;
}
