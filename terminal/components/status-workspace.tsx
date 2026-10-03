"use client";
import {useEffect,useState} from 'react';
import {api} from '@/lib/api';
import {ko} from '@/lib/presentation';
import {Evidence} from './evidence';
export function StatusWorkspace(){
 const [providers,setProviders]=useState<any[]>([]),[runtime,setRuntime]=useState<any>(null),[error,setError]=useState('');
 useEffect(()=>{const load=()=>{void api.resource('/api/v1/providers').then(r=>{if(r.ok){setProviders(r.data.providers);setError('')}else setError('분석 API 연결 실패')});void api.resource('/api/v1/dashboard/data-status').then(r=>{if(r.ok)setRuntime(r.data)})};load();const timer=setInterval(load,30000);return()=>clearInterval(timer)},[]);
 return <div className="workspace"><header className="page-heading"><div><h1>데이터 상태</h1><p>공급자 미연결 · 권한 필요 항목은 모듈별로 제한됩니다. 최근 수집과 실제 관측 신선도는 별개입니다.</p></div></header>{error&&<p role="alert">{error}</p>}<section className="panel"><h2>공급자 상태</h2><div className="table-scroll"><table><thead><tr>{['공급자','설정','연결','최근 성공 수집','수집 신선도','권한','영향 모듈','안전한 오류 안내'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{providers.map(p=><tr key={p.provider_id}><th>{p.provider_name}</th><td>{p.configured?'설정됨':'미설정'}</td><td>{ko(p.connection_status)}</td><td>{p.last_success??'—'}</td><td>{ko(p.freshness_status)}</td><td>{p.entitled===null?'미확인':p.entitled?'확인':'권한 필요'}</td><td>{p.affected_components.map(ko).join(' · ')}</td><td>{p.error_message_safe??'—'}</td></tr>)}</tbody></table></div></section><section className="panel"><h2>실제 수집 데이터 · 출처/관측/수집 시각</h2><Evidence value={runtime}/></section></div>
}
