import { describe,it,expect } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { Axis1Summary } from '../components/axis1-workspace';
import { regimeSchema } from '../lib/contracts';
describe('Axis1 frontend regime contract',()=>{
 it('accepts reduced FRED macro after collection and does not silently accept missing freshness label',()=>{
  const regime={final_regime:'Reflation_Recovery',statistical_regime:'NOT_RERUN_FROZEN_ENGINE',
   economic_regime:'Reflation_Recovery',risk_overlay:'Mixed_Neutral',confidence:null,
   evidence_state:'DESCRIPTIVE_ONLY_UNVALIDATED_REDUCED_FEATURES',
   effective_date:'2026-10-15T03:23:09+00:00',recorded_at:'2026-10-15T03:23:09+00:00',
   freshness_status:'CURRENT_SCHEDULED',freshness_label_ko:'현재 FRED 관측 기반 · 설명 분석',
   source_mode:'REDUCED_FEATURE_MACRO_CONTEXT_V1',refit_performed:false};
  expect(regimeSchema.safeParse(regime).success).toBe(true);
  const {freshness_label_ko: omitted,...withoutLabel}=regime;
  expect(omitted).toBeTruthy();
  expect(regimeSchema.safeParse(withoutLabel).success).toBe(false);
 });
});

describe('Axis1 evidence boundaries',()=>{
 it('shows missing coverage and rejects candidate without invented probabilities',()=>{
  const html=renderToStaticMarkup(<Axis1Summary data={{status:'INSUFFICIENT_CORE_INPUTS',computed_at:'2026-10-15T00:00Z',markets:[{asset:'NQ',status:'UNAVAILABLE_OR_STALE',momentum_20_sessions:null}],validation:{adopted:false,rejection_reasons:['NO_ROBUST_BASELINE_IMPROVEMENT']},event_risk:{status:'UNKNOWN_INCOMPLETE_COVERAGE'},news:{status:'UNKNOWN_COVERAGE'}}}/>);
  expect(html).toContain('핵심 자료 부족');expect(html).toContain('새 예측 모델 미채택');expect(html).toContain('뉴스 수신 범위 미확인');expect(html).toContain('실제 CME NQ/MNQ');expect(html).not.toContain('50.00%');
 });
 it('escapes untrusted news text',()=>{
 const html=renderToStaticMarkup(<Axis1Summary data={{markets:[],news:{events:[{event_id:'x',text:'<script>alert(1)</script>'}]},validation:{}}}/>);
 expect(html).toContain('&lt;script&gt;');expect(html).not.toContain('<script>');
 });
});
