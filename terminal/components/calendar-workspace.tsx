"use client";

import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import type { CalendarEvent } from "@/lib/contracts";
import { Empty, SectionTitle } from "./macro-workspace";

const filters=["전체","거시경제","Fed/금리","기업실적","에너지","CFTC","선물/옵션","비정기 이벤트"];
const views=["월간","주간","리스트"];
const kst=(value:string|null)=>value?new Intl.DateTimeFormat("ko-KR",{timeZone:"Asia/Seoul",dateStyle:"medium",timeStyle:"short"}).format(new Date(value)):"시간 미확정";

export function CalendarWorkspace(){
 const [events,setEvents]=useState<CalendarEvent[]>([]);const [view,setView]=useState("월간");const [filter,setFilter]=useState("전체");const [month,setMonth]=useState(new Date(Date.UTC(2026,9,1)));const [selected,setSelected]=useState<CalendarEvent|null>(null);
 useEffect(()=>{void api.calendar().then(r=>{if(r.ok)setEvents((r.data as {events:CalendarEvent[]}).events);});},[]);
 const monthEvents=useMemo(()=>events.filter(event=>{if(!event.scheduled_time)return false;const date=new Date(event.scheduled_time);return date.getUTCFullYear()===month.getUTCFullYear()&&date.getUTCMonth()===month.getUTCMonth();}),[events,month]);
 const visible=filter==="전체"?monthEvents:monthEvents.filter(e=>filter==="거시경제"?e.event_type==="ECONOMIC":e.title_ko.includes(filter));
 const move=(delta:number)=>setMonth(new Date(Date.UTC(month.getUTCFullYear(),month.getUTCMonth()+delta,1)));
 return <div className="workspace calendar-workspace">
  <header className="page-heading"><div><span className="eyebrow">이벤트 캘린더 · 공식 검증 일정</span><h1>이벤트 캘린더</h1><p>공식 출처의 검증된 일정만 표시하며 승인된 공급자가 없으므로 컨센서스는 NULL입니다.</p></div><span className="status">통합 캘린더</span></header>
  <div className="calendar-controls"><div className="view-tabs">{views.map(item=><button className={view===item?"active":""} onClick={()=>setView(item)} key={item}>{item}</button>)}</div><div className="month-nav"><button onClick={()=>move(-1)}>‹</button><strong>{month.getUTCFullYear()}년 {month.getUTCMonth()+1}월</strong><button onClick={()=>move(1)}>›</button></div></div>
  <div className="event-filters">{filters.map(item=><button className={filter===item?"active":""} onClick={()=>setFilter(item)} key={item}>{item}</button>)}</div>
  <section className={`panel calendar-${view}`} data-testid="calendar-shell"><SectionTitle title={`${view} 보기`} meta="KST 표시 · 원본 시간대 보존"/>
   {visible.length?<div className={view==="월간"?"month-grid":"event-list"}>{visible.map(event=><button className="event-card" onClick={()=>setSelected(event)} key={event.event_id}><b>{event.title_ko}</b><span>{kst(event.scheduled_time)}</span><small>{event.verification_status} · {event.affected_assets.join(" / ")}</small></button>)}</div>:<Empty text="이 달에 검증된 일정이 없습니다. 미래 이벤트를 임의 생성하지 않습니다."/>}
  </section>
  <section className="panel consensus-policy"><b>컨센서스 공급자 없음</b><span>NULL을 0이나 이전값으로 대체하지 않습니다.</span></section>
  {selected&&<aside className="event-drawer" data-testid="event-detail"><button onClick={()=>setSelected(null)}>닫기</button><h2>{selected.title_ko}</h2><p>KST {kst(selected.scheduled_time)}</p><p>원본 시간대 {selected.timezone}</p><dl><dt>이전값</dt><dd>{selected.prior??"—"}</dd><dt>컨센서스</dt><dd>{selected.consensus??"컨센서스 공급자 없음"}</dd><dt>실제값</dt><dd>{selected.actual??"—"}</dd><dt>수정값</dt><dd>{selected.revised??"—"}</dd><dt>서프라이즈</dt><dd>{selected.surprise??"—"}</dd></dl><p>{selected.transmission}</p><p>{selected.source} · {selected.verification_status}</p><p>{selected.scenario_link_status} · {selected.chart_marker_status}</p></aside>}
 </div>;
}
