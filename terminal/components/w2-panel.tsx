'use client';
import {useEffect,useState} from 'react';
import {z} from 'zod';
import {api} from '@/lib/api';
export const w2Schema=z.object({version:z.literal('w2.status.v1'),status:z.string(),
 cloud_status:z.literal('CLOUD_HOSTING_PENDING_COUPON'),cloud_deployed:z.literal(false),hosted_native_verified:z.literal(false),
 execution_permitted:z.literal(false),approved_models:z.literal(0),
 crash_sites_passed:z.number().int().nonnegative().optional(),native_model_cases:z.number().int().nonnegative().optional(),
 real_replay_rows:z.number().int().nonnegative().optional(),architecture_decision:z.string()});
type State=z.infer<typeof w2Schema>;
export function W2Panel({initial=null}:{initial?:State|null}={}){
 const [s,setS]=useState(initial),[error,setError]=useState('');
 useEffect(()=>{let live=true;const load=async()=>{const r=await api.resource('/api/v1/trading/bplus/w2');if(!live)return;
 const parsed=r.ok?w2Schema.safeParse(r.data):null;if(parsed?.success){setS(parsed.data);setError('');}else setError('W2 검증 결과 확인 실패');};
 void load();const timer=setInterval(()=>void load(),10000);return()=>{live=false;clearInterval(timer);};},[]);
 return <section className="panel" aria-label="W2 영속성·배포 준비"><h2>W2 · 영속성·ProgramGarden·배포 준비</h2>
 <p>클라우드 무료 쿠폰 미지급 · 실제 배포 미완료 · 주문 잠금 · 승인 모델 0개</p>
 {error&&<p role="alert">{error}</p>}{s&&<><p>상태: {s.status}</p><p>{s.cloud_status}</p>
 <p>로컬 강제 종료 복구 {s.crash_sites_passed??'미확인'}개 지점 · 로컬 SDK 모델 검증 {s.native_model_cases??'미확인'}건 · 실제 MNQ 과거 재생 {s.real_replay_rows??'미확인'}행</p>
 <p>구조 결정: {s.architecture_decision} · 기존 DB 손상 원인과 24시간 안정성은 미확정입니다.</p></>}
 </section>;
}
