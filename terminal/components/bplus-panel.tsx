'use client';
import {useEffect,useState} from 'react';
import {z} from 'zod';
import {api} from '@/lib/api';
import {NumericModelPanel} from './numeric-model-panel';
import {ExploratoryPanel} from './exploratory-panel';
export const bplusStatusSchema=z.object({version:z.literal('2.0.0'),mode:z.string(),status:z.string(),execution_permitted:z.literal(false),
 stage1:z.literal('BLOCKED'),blockers:z.array(z.string()),weekly:z.object({rule_status:z.string(),weekly_qualified_trade_count:z.number().int().nullable(),
 observed_entry_orders:z.number(),target_minimum:z.number(),deadline_risk:z.string()}).passthrough(),
 approved_real_strategies:z.literal(0),account_risk:z.object({state:z.string(),initial_equity:z.number()}).passthrough().nullable(),
 decision:z.record(z.string(),z.any()).nullable(),technical_daily:z.any(),cplus_required_after:z.string().nullable().optional(),
 equity_usd:z.number().nullable().optional(),return_fraction:z.number().nullable().optional(),mdd_fraction:z.number().nullable().optional(),snapshot_time_utc:z.string().optional(),snapshot_scope:z.string().optional(),axis1_context:z.any()}).passthrough();
type State=z.infer<typeof bplusStatusSchema>;
export function BPlusPanel({initial=null}:{initial?:State|null}={}){
 const [state,setState]=useState<State|null>(initial),[error,setError]=useState('');
 useEffect(()=>{let alive=true;const load=async()=>{const r=await api.resource('/api/v1/trading/bplus');if(!alive)return;
  const parsed=r.ok?bplusStatusSchema.safeParse(r.data):null;
  if(parsed?.success){setState(parsed.data);setError('');}else setError('B+ 상태 확인 실패 · 마지막 스냅샷을 실시간으로 사용하지 않습니다.');};
 void load();const id=setInterval(()=>void load(),10000);return()=>{alive=false;clearInterval(id);};},[]);
 const d=state?.decision,technical=state?.technical_daily?.features;
 return <section className="panel" aria-label="B+ 전략·위험·주간 규정 관제"><h2>B+ v2 · 전략 통합 관제</h2>
  <p>연구·가상 체결 전용 · 실제 주문 비활성화 · Stage 1 BLOCKED</p>
  {error&&<p role="alert">{error}</p>}
  {!state?<p>B+ 상태 확인 중</p>:<>
   <div className="metric-grid"><p>계좌 위험: {state.account_risk?.state??'가상 실행 전'}</p>
    <p>초기 순자산: {state.account_risk?.initial_equity.toLocaleString('en-US')??'미설정'}</p>
    <p>주간 인정 거래: {state.weekly.weekly_qualified_trade_count??'미확인'} / 최소 {state.weekly.target_minimum}회</p>
    <p>관측된 진입 체결 주문: {state.weekly.observed_entry_orders}회</p></div>
   <p>B+ 가상 수익률: {state.return_fraction==null?'미실행':(state.return_fraction*100).toFixed(3)+'%'} · 가상 MDD: {state.mdd_fraction==null?'미실행':(state.mdd_fraction*100).toFixed(3)+'%'} · 대회 수익률·MDD 결합 산식 미확인</p>
   <p>공식 인정 정책: {state.weekly.rule_status} · 미달 위험: {state.weekly.deadline_risk}. 주문 전송을 인정 거래로 세지 않습니다.</p>
   <p>초기 자산 -6% SOFT_PAUSE / -10% HARD_LOCKOUT · 주간 요건은 위험 한도를 우회하지 않습니다.</p>
   <p>승인된 실데이터 전략: {state.approved_real_strategies}개 · 판단: {d?.side??'NO_TRADE'} · 가상 후보 수량: {d?.quantity??0}계약</p>
   <p>Axis 1 연결: 구조 매크로 {state.axis1_context?.macro?.status??'미확인'} · 전술 {state.axis1_context?.tactical?.status??'미확인'} · 뉴스 {state.axis1_context?.news?.status??'미확인'} · 설명 분석이며 과거 PIT 승인 아님</p>
   <p>전략군 TREND · BREAKOUT · PULLBACK · MEAN_REVERSION · EVENT · NO_TRADE. 신호 충돌은 비용 차감 기대효용으로 비교합니다.</p>
   <p>C+ 전체 재분석: {state.cplus_required_after?'필수 · 재진입 차단':'청산 후 3계층·7개 가격 프레임 재평가'}</p>
   {state.snapshot_time_utc&&<p>저장된 가상 스냅샷: {state.snapshot_time_utc} · {state.snapshot_scope} · 실시간 상태 아님</p>}
   {technical&&<p>일봉 보조 분석: MA20 {technical.ma?.['20']?.toFixed(2)??'부족'} / MA50 {technical.ma?.['50']?.toFixed(2)??'부족'} / MA100 {technical.ma?.['100']?.toFixed(2)??'부족'} / MA200 {technical.ma?.['200']?.toFixed(2)??'부족'} · 관측일 라벨 {technical.as_of} · Yahoo 연속선물 보조자료, MNQ 체결 가격 아님</p>}
   <p>이벤트 30일 상세 / 90일 중기 시나리오 지원 · 현재 확인된 일정은 입력 자료에 한정합니다.</p>
   <ul>{state.blockers.map(b=><li key={b}>{b}</li>)}</ul>
  </>}
  <ExploratoryPanel/>
  <NumericModelPanel/>
 </section>;
}
