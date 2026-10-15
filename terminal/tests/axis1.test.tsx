import { describe,it,expect } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { Axis1Summary } from '../components/axis1-workspace';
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
