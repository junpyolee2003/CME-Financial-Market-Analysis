'use client';
import {useEffect,useState} from 'react';
import {z} from 'zod';
import {api} from '@/lib/api';
export const exploratorySchema=z.object({version:z.literal('retrospective.status.v1'),scope:z.literal('EXPLORATORY_RETROSPECTIVE'),status:z.string(),
 stage1_engineering:z.string(),exploratory_use:z.literal('PERMITTED'),pit_certified:z.literal(false),actual_models_trained:z.number().int().nonnegative(),
 approved_strategies:z.literal(0),execution_permitted:z.literal(false),telegram_live:z.literal(false),source_rows:z.number().nullable(),
 partition_rows:z.record(z.string(),z.number()),blockers:z.array(z.string()),report_hash:z.string().optional(),coverage:z.number().optional(),
 comparisons:z.array(z.object({key:z.string(),one_mnq:z.object({net_pnl_usd:z.number(),trade_count:z.number(),mdd_fraction:z.number(),cvar95_loss_usd:z.number().nullable()}).passthrough(),
 holdout_metrics:z.object({brier:z.number().nullable()}).passthrough()}).passthrough()),news_ablations:z.record(z.string(),z.string()).optional()}).passthrough();
type State=z.infer<typeof exploratorySchema>;
export function ExploratoryPanel({initial=null}:{initial?:State|null}={}){
 const [state,setState]=useState<State|null>(initial),[error,setError]=useState('');
 useEffect(()=>{let live=true;const read=async()=>{const r=await api.resource('/api/v1/trading/bplus/exploratory');if(!live)return;
 const value=r.ok?exploratorySchema.safeParse(r.data):null;if(value?.success){setState(value.data);setError('');}else setError('실데이터 연구 증거 확인 실패');};
 void read();const id=setInterval(()=>void read(),10000);return()=>{live=false;clearInterval(id);};},[]);
 return <section className="panel" aria-label="MNQ 실데이터 탐색 연구"><h2>MNQ 실제 자료 · 탐색 연구</h2>
 <p>MNQ 단일 월물 회고 연구 · NQ 연속선물 아님 · PIT 인증 미완 · 전략 승인 0개 · 주문 잠금</p>
 {error&&<p role="alert">{error}</p>}{state&&<>
 <p>Stage 1 엔지니어링 {state.stage1_engineering} · 탐색 사용 {state.exploratory_use} · 결과 {state.status}</p>
 <p>원본 {state.source_rows?.toLocaleString()??'미확인'}행 · 실제 자료 학습 모델 {state.actual_models_trained}개 · 관측 특징 {state.coverage??0}종</p>
 <p>광범위 학습행 {state.partition_rows.BROAD??0} / 21세션 비교행 {state.partition_rows.CLEAN21??0}. 품질·빈티지·수신 시각 제약을 보존합니다.</p>
 <p>뉴스 비교: {state.news_ablations?.TECH_NEWS??'UNAVAILABLE'} · 실제 Telegram 연결 미확인</p>
 <p>아래는 같은 시간 구간의 회고 검증입니다. 1 MNQ·초기 $100,000 기준 close-to-close 가정이며 실제 체결·PIT 수익성 인증이 아닙니다.</p>
 {!!state.comparisons.length&&<div style={{overflowX:'auto'}}><table><thead><tr><th>모델</th><th>거래</th><th>순손익 USD</th><th>MDD</th><th>CVaR95 USD</th><th>Brier</th></tr></thead><tbody>
 {state.comparisons.map(c=><tr key={c.key}><td>{c.key}</td><td>{c.one_mnq.trade_count}</td><td>{c.one_mnq.net_pnl_usd.toFixed(2)}</td><td>{(c.one_mnq.mdd_fraction*100).toFixed(3)}%</td><td>{c.one_mnq.cvar95_loss_usd?.toFixed(2)??'없음'}</td><td>{c.holdout_metrics.brier?.toFixed(4)??'교정 없음'}</td></tr>)}
 </tbody></table></div>}
 {state.report_hash&&<p>실데이터 연구 보고서 hash: {state.report_hash}</p>}
 <ul>{state.blockers.map(b=><li key={b}>{b}</li>)}</ul></>}
 </section>;
}
