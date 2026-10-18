"""Self-contained interactive result table plus ordinary exportable plots."""
from pathlib import Path
import base64,html,json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def build_dashboard(out):
    import markdown2
    out=Path(out);summary=json.loads((out/'summary.json').read_text());top=pd.read_csv(out/'top_candidates.csv');allrows=pd.read_csv(out/'experiments.csv')
    figdir=out/'figures';figdir.mkdir(exist_ok=True);plt.rcParams.update({'figure.dpi':140,'font.size':9})
    fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained')
    labels=[]
    for i,(_,r)in enumerate(top.iterrows()):
        cid=r.candidate_id;labels.append(cid)
        vv=allrows[allrows.candidate_id==cid].sort_values('cost_multiplier')
        axes[0].plot(vv.cost_multiplier,vv.net_usd,marker='o',label=cid)
        p=out/'equity'/(cid+'.csv.gz')
        if p.exists():
            e=pd.read_csv(p,index_col=0,parse_dates=True);axes[1].plot(e.index,e.iloc[:,0]-100000,label=cid)
    axes[0].axhline(0,c='gray',lw=.8);axes[0].set(xlabel='Cost multiplier',ylabel='Research net USD',title='Post-hoc top candidates: costs1/2/4x',xticks=[1,2,4])
    axes[1].axhline(0,c='gray',lw=.8);axes[1].set(xlabel='Observed date',ylabel='MTM P&L USD',title='Same one-contract research capital')
    axes[1].legend(loc='best',fontsize=6);fig.savefig(figdir/'results.png');plt.close(fig)
    image=base64.b64encode((figdir/'results.png').read_bytes()).decode()
    df=allrows.replace({np.nan:None});data=json.dumps(df.to_dict('records'),ensure_ascii=False)
    article=markdown2.markdown((out/'REPORT_KO.md').read_text(),extras=['tables','fenced-code-blocks'])
    template='''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Work12 실제 학습·백테스트</title>
<style>body{font:15px/1.6 system-ui,sans-serif;background:#f3f5f8;color:#17212b;margin:0}main{max-width:1450px;margin:auto;padding:28px}h1{margin-bottom:4px}p{max-width:1100px}.cards{display:flex;flex-wrap:wrap;gap:12px}.card{background:white;border:1px solid #d9e1e9;border-radius:10px;padding:14px 22px}.card b{display:block;font-size:25px}section,details{background:white;padding:20px;border-radius:10px;margin-top:20px}img{width:100%;height:auto}label{margin-right:18px}select,input{padding:7px;border:1px solid #ccd4dd;border-radius:5px}table{border-collapse:collapse;width:100%;font-size:12px}th,td{padding:8px;text-align:right;border-bottom:1px solid #e7ecf1;white-space:nowrap}th{position:sticky;top:0;background:#eaf0f6;cursor:pointer}td:first-child,th:first-child{text-align:left}.scroll{overflow:auto;max-height:680px}.negative{color:#b52d37}.positive{color:#116b4d}article table{display:block;overflow:auto}summary{cursor:pointer;font-weight:700}footer{font-size:12px;color:#5c6d7d;margin-top:24px}</style>
<main><h1>Work12 · MNQ AI 다중 모델 연구</h1><p>실제 학습·순차 백테스트·재현 완료. 기노출 자료의 후향적 WFO이며, 독립 검증·실제 MNQ 체결·운영 승인과 구분합니다.</p>
<div class="cards"><div class="card">실제 가격/일봉 fit<b>FITCOUNT</b></div><div class="card">전체 설정<b>CONFIGCOUNT</b></div><div class="card">비용 시나리오<b>ROWCOUNT</b></div><div class="card">1x 비용 양수 설정<b>POSITIVECOUNT</b></div><div class="card">승인 모델 / 외부 주문<b>0 / 0</b></div></div>
<section><img src="data:image/png;base64,IMAGE_DATA" alt="실제 상위 후보 비용 민감도와 일별 MTM"></section>
<section><h2>전체 실험 비교</h2><p>Sharpe 내림차순. 열 제목으로 정렬할 수 있습니다. 수익·거래 수·노출도를 함께 확인하세요.</p>
<label>모델<select id="model"><option value="">전체</option><option>A</option><option>B</option><option>C</option></select></label><label>뉴스<select id="policy"><option value="">전체</option><option>P</option><option>F</option><option>D</option></select></label><label>비용<select id="cost"><option>1</option><option>2</option><option>4</option></select></label><label>검색<input id="search" placeholder="lightgbm, tcn..."></label><label>표시<select id="limit"><option>100</option><option>500</option><option value="99999">전체</option></select></label><p id="count"></p><div class="scroll"><table><thead><tr id="head"></tr></thead><tbody id="body"></tbody></table></div></section>
<section><h2>공식 진척은 유지</h2><p>수용23/25 =22 PASS_TESTED+1 ACCEPTED_BY_POLICY · 신규 승격0<br>Stage S0–S6:80 /100 /100 /80 /100 /20 /45%<br>Axis1/2/3:80 /85.33 /45% · 이 수치는 수익성 또는 실거래 준비율이 아닙니다.</p></section>
<details><summary>전체 분석·방법·부정 증거·한계</summary><article>REPORT_ARTICLE</article></details>
<footer>연속 NQ 가격의 MNQ $2/point 연구 환산. 뉴스 실수신은 미확보이며 게시+지연 가정. 실제 계좌·주문·유료 배포 없음. 최종 재학습 모델은 별도 미검증 버전입니다.</footer></main>
<script>const rows=ROW_DATA;const fields=['candidate_id','trades','net_usd','mean_trade_usd','profit_factor','sharpe','max_drawdown_pct_initial','mean_R','exposure','censored_trades','sample_eligible'];let sort='sharpe',desc=true;const el=x=>document.getElementById(x);function draw(){let rr=rows.filter(r=>(!el('model').value||r.model===el('model').value)&&(!el('policy').value||r.policy===el('policy').value)&&r.cost_multiplier===+el('cost').value&&r.candidate_id.includes(el('search').value.toLowerCase()));rr.sort((a,b)=>{let x=a[sort],y=b[sort];return (typeof x==='number'?(x??-1e99)-(y??-1e99):String(x).localeCompare(String(y)))*(desc?-1:1)});el('count').textContent=rr.length+'개 조건 일치 / 전체 '+rows.length+'개 비용 시나리오';el('body').replaceChildren();for(const r of rr.slice(0,+el('limit').value)){const tr=document.createElement('tr');for(const f of fields){const td=document.createElement('td');const v=r[f];td.textContent=v===null?'—':typeof v==='number'?v.toLocaleString(undefined,{maximumFractionDigits:4}):String(v);if(f==='net_usd')td.className=v<0?'negative':'positive';tr.append(td)}el('body').append(tr)}}for(const f of fields){const th=document.createElement('th');th.textContent=f;th.onclick=()=>{desc=sort===f?!desc:true;sort=f;draw()};el('head').append(th)}for(const id of ['model','policy','cost','search','limit'])el(id).oninput=draw;draw();</script></html>'''
    for key,value in [('FITCOUNT',summary['price_daily_actual_fit_calls']),('CONFIGCOUNT',summary['research_configurations']),('ROWCOUNT',summary['cost_scenario_rows']),('POSITIVECOUNT',summary['positive_at_1x'])]:template=template.replace(key,str(value))
    template=template.replace('IMAGE_DATA',image).replace('REPORT_ARTICLE',article).replace('ROW_DATA',data)
    (out/'dashboard.html').write_text(template)
