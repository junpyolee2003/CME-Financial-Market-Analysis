'use client';
import {useState,useEffect} from 'react';
import {z} from 'zod';
import {api} from '@/lib/api';
export const r1Schema=z.object({version:z.literal('r1.status.v1'),scope:z.literal('EXPLORATORY_RETROSPECTIVE'),status:z.string(),execution_permitted:z.literal(false),approved_models:z.literal(0),
 actual_forward_rows:z.number().int().nonnegative(),forward_predictions:z.number().int().nonnegative(),matured_outcomes:z.number().int().nonnegative(),actual_nq_rows:z.number().int().nonnegative(),news_rows:z.number().int().nonnegative(),
 new_models:z.number().int().nonnegative(),old_966_used:z.literal(false),independent_final_rows:z.number().int().nonnegative(),blockers:z.array(z.string()),
 comparisons:z.array(z.object({key:z.string(),net_usd:z.number(),cost2_usd:z.number(),cost4_usd:z.number(),delta_cost2_usd:z.number(),trades:z.number()}))});
type State=z.infer<typeof r1Schema>;
export function R1Panel({initial=null}:{initial?:State|null}={}){
 const [s,setS]=useState(initial),[error,setError]=useState('');
 useEffect(()=>{let live=true;const load=async()=>{const r=await api.resource('/api/v1/trading/bplus/r1');if(!live)return;const p=r.ok?r1Schema.safeParse(r.data):null;if(p?.success){setS(p.data);setError('');}else setError('R1 검증 결과 확인 실패');};
 void load();const t=setInterval(()=>void load(),10000);return()=>{live=false;clearInterval(t);};},[]);
 return <section className="panel" aria-label="R1 Forward·NQ·CFA 검증"><h2>R1 · 독립 데이터와 CFA 특징 연구</h2><p>개발용 WFO · 새 독립 수익성 검증 아님 · 승인 0개 · 주문 잠금</p>{error&&<p role="alert">{error}</p>}
 {s&&<><p>실제 Forward 수신 {s.actual_forward_rows}행 · 사전 예측 {s.forward_predictions}건 · 확정 정답 {s.matured_outcomes}건</p>
 <p>검증된 NQ 분봉 {s.actual_nq_rows}행 · 실제 뉴스 {s.news_rows}건 · 추가 학습 모델 {s.new_models}개</p><p>시세 전용 피드 연결과 독립 평가 자료는 미확보입니다. 합성 테스트 수를 실제 수신으로 계산하지 않습니다.</p>
 {!!s.comparisons.length&&<div style={{overflowX:'auto'}}><table><thead><tr><th>연구 후보</th><th>거래</th><th>순손익 USD</th><th>비용 2배</th><th>비용 4배</th><th>기준선 대비 2배 비용 증분</th></tr></thead><tbody>
 {s.comparisons.map(c=><tr key={c.key}><td>{c.key}</td><td>{c.trades}</td><td>{c.net_usd.toFixed(2)}</td><td>{c.cost2_usd.toFixed(2)}</td><td>{c.cost4_usd.toFixed(2)}</td><td>{c.delta_cost2_usd.toFixed(2)}</td></tr>)}
 </tbody></table></div>}<ul>{s.blockers.map(b=><li key={b}>{b}</li>)}</ul></>}
 </section>;
}
