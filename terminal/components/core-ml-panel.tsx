'use client';
import {useState,useEffect} from 'react';
import {z} from 'zod';
import {api} from '@/lib/api';
export const coreSchema=z.object({version:z.literal('core_ml.status.v1'),scope:z.literal('EXPLORATORY_RETROSPECTIVE'),status:z.string(),
 execution_permitted:z.literal(false),approved_models:z.literal(0),pit_certified:z.literal(false),new_final_holdout:z.string(),old_966_reused:z.literal(false),
 models_trained:z.number().int().nonnegative(),blockers:z.array(z.string()),comparisons:z.array(z.object({key:z.string(),net_usd:z.number(),cost2_usd:z.number(),cost4_usd:z.number(),trades:z.number(),brier:z.number().nullable()}))});
type State=z.infer<typeof coreSchema>;
export function CoreMLPanel({initial=null}:{initial?:State|null}={}){
 const [s,setS]=useState(initial),[error,setError]=useState('');
 useEffect(()=>{let live=true;const read=async()=>{const r=await api.resource('/api/v1/trading/bplus/core-ml');if(!live)return;const p=r.ok?coreSchema.safeParse(r.data):null;
 if(p?.success){setS(p.data);setError('');}else setError('핵심 ML 검증 결과 확인 실패');};void read();const t=setInterval(()=>void read(),10000);return()=>{live=false;clearInterval(t);};},[]);
 return <section className="panel" aria-label="핵심 ML 개발 검증"><h2>핵심 ML · 개발용 시간순 검증</h2>
 <p>기존 966행 홀드아웃 재사용 금지 · 독립 최종 평가 자료 없음 · Forward Evaluation 대기</p>
 <p>실제 전략 승인 0개 · PIT 미인증 · 주문 잠금</p>{error&&<p role="alert">{error}</p>}
 {s&&<><p>실제 학습 모델 {s.models_trained}개 · {s.status}</p><p>Ridge · Logistic · LightGBM · XGBoost. 아래 손익은 개발용 WFO close-to-close 연구이며 실제 체결 성과가 아닙니다.</p>
 {!!s.comparisons.length&&<div style={{overflowX:'auto'}}><table><thead><tr><th>모델</th><th>거래</th><th>순손익 USD</th><th>비용 2배</th><th>비용 4배</th><th>Brier</th></tr></thead><tbody>
 {s.comparisons.map(c=><tr key={c.key}><td>{c.key}</td><td>{c.trades}</td><td>{c.net_usd.toFixed(2)}</td><td>{c.cost2_usd.toFixed(2)}</td><td>{c.cost4_usd.toFixed(2)}</td><td>{c.brier?.toFixed(4)??'없음'}</td></tr>)}
 </tbody></table></div>}<ul>{s.blockers.map(b=><li key={b}>{b}</li>)}</ul></>}
 </section>;
}
