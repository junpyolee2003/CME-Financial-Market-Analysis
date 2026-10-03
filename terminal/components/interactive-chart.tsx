"use client";

import { useEffect, useRef, useState } from "react";
import { CandlestickSeries, ColorType, LineSeries, createChart, type IChartApi, type UTCTimestamp } from "lightweight-charts";

export type ChartBar={event_time:string;open:number;high:number;low:number;close:number;volume:number|null};

export function InteractiveChart({bars=[],scalar=false}:{bars?:ChartBar[];scalar?:boolean}){
 const host=useRef<HTMLDivElement>(null); const [mode,setMode]=useState<"CANDLE"|"LINE">(scalar?"LINE":"CANDLE");
 useEffect(()=>{if(!host.current)return;let chart:IChartApi|undefined;
  chart=createChart(host.current,{height:350,layout:{background:{type:ColorType.Solid,color:"#14162b"},textColor:"#a5a7c7"},grid:{vertLines:{color:"#242844"},horzLines:{color:"#242844"}},rightPriceScale:{borderColor:"#343858"},timeScale:{borderColor:"#343858",timeVisible:true}});
  if(mode==="CANDLE"&&!scalar){const series=chart.addSeries(CandlestickSeries,{upColor:"#47e69a",downColor:"#ff7285",wickUpColor:"#47e69a",wickDownColor:"#ff7285",borderVisible:false});series.setData(bars.map(b=>({time:(Date.parse(b.event_time)/1000) as UTCTimestamp,open:b.open,high:b.high,low:b.low,close:b.close})));}
  else {const series=chart.addSeries(LineSeries,{color:"#7478ff",lineWidth:2});series.setData(bars.map(b=>({time:(Date.parse(b.event_time)/1000) as UTCTimestamp,value:b.close})));}
  chart.timeScale().fitContent(); const observer=new ResizeObserver(entries=>chart?.applyOptions({width:entries[0].contentRect.width}));observer.observe(host.current);
  return()=>{observer.disconnect();chart?.remove();};},[bars,mode,scalar]);
 return <section className="interactive-chart" data-testid="interactive-chart"><div className="chart-toolbar"><button disabled={scalar} className={mode==="CANDLE"?"active":""} onClick={()=>setMode("CANDLE")}>캔들</button><button className={mode==="LINE"?"active":""} onClick={()=>setMode("LINE")}>라인</button><span>1일</span><span>1주</span><span>줌 · 팬 · 크로스헤어</span></div><div ref={host} className="chart-canvas"/><p>보조 연속선물 · AUXILIARY_RESEARCH_CONTEXT · 실제 라이브 계약 아님</p></section>;
}
