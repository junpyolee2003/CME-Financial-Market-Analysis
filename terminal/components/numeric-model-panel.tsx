'use client';
import {useState,useEffect} from 'react';
import {z} from 'zod';
import {api} from '@/lib/api';
export const numericStatusSchema=z.object({version:z.literal('numeric.shadow.v1'),stage1:z.literal('BLOCKED'),
 scope:z.literal('RESEARCH_ONLY'),status:z.string(),execution_permitted:z.literal(false),validated_models:z.literal(0),
 calibrated_real_probability:z.null(),real_model_adoptions:z.literal(0),blockers:z.array(z.string()),qa_rows:z.number().optional(),
 feature_dictionary_count:z.number().optional(),qa_report_hash:z.string().optional(),shadow_hash:z.string().optional(),
 qa_comparisons:z.array(z.object({key:z.string(),walk_forward_net:z.number(),holdout:z.object({trade_count:z.number(),
 expected_net_per_trade:z.number().nullable(),mdd_fraction:z.number(),cvar95_loss_fraction:z.number().nullable(),brier:z.number().nullable()}).passthrough()})).optional()}).passthrough();
type State=z.infer<typeof numericStatusSchema>;
export function NumericModelPanel({initial=null}:{initial?:State|null}={}){
 const [state,setState]=useState<State|null>(initial),[error,setError]=useState('');
 useEffect(()=>{let live=true;const read=async()=>{const r=await api.resource('/api/v1/trading/bplus/numeric');if(!live)return;
 const parsed=r.ok?numericStatusSchema.safeParse(r.data):null;if(parsed?.success){setState(parsed.data);setError('');}else setError('정량 모델 증거 확인 실패');};
 void read();const id=setInterval(()=>void read(),10000);return()=>{live=false;clearInterval(id);};},[]);
 return <section className="panel" aria-label="B+ 정량 모델 검증"><h2>B+ 정량 ML · Shadow</h2>
 <p>실데이터 승인 모델 0개 · 실데이터 교정 확률 없음 · Stage 1 BLOCKED · 주문 비활성화</p>
 <p>뉴스 추출 점수와 실제 NQ 반응은 별도 특징입니다. 누락값은 중립 점수가 아닙니다.</p>
 {error&&<p role="alert">{error}</p>}{state&&<>
 <p>검증 상태: {state.status} · 수치 데이터 사전 {state.feature_dictionary_count??'미확인'}개 · 합성 QA {state.qa_rows??0}행</p>
 <p>아래 성과는 합성 데이터의 코드 검증 결과이며 시장 수익성이 아닙니다. 5·15·60분, Ridge·Logistic, 동일 시간순 비교입니다.</p>
 {!!state.qa_comparisons?.length&&<div style={{overflowX:'auto'}}><table><thead><tr><th>비교</th><th>QA 거래</th><th>QA 순기대/거래</th><th>QA MDD</th><th>QA Brier</th></tr></thead><tbody>
 {state.qa_comparisons.map(r=><tr key={r.key}><td>{r.key}</td><td>{r.holdout.trade_count}</td><td>{r.holdout.expected_net_per_trade?.toExponential(3)??'없음'}</td><td>{(r.holdout.mdd_fraction*100).toFixed(3)}%</td><td>{r.holdout.brier?.toFixed(4)??'교정 없음'}</td></tr>)}
 </tbody></table></div>}
 <p>데이터·모델·교정 버전과 특징 해시를 저장합니다. 일반 점수를 상승 확률로 표시하지 않습니다.</p>
 {state.qa_report_hash&&<p>학습 보고서 hash: {state.qa_report_hash}</p>}{state.shadow_hash&&<p>Shadow 재현 hash: {state.shadow_hash}</p>}
 <ul>{state.blockers.map(x=><li key={x}>{x}</li>)}</ul></>}
 </section>;
}
