import {test,expect} from '@playwright/test';
test('B+ production API and dashboard remain blocked and distinguish weekly rules',async({page,request})=>{
 const response=await request.get('http://127.0.0.1:8000/api/v1/trading/bplus');expect(response.ok()).toBeTruthy();
 const value=await response.json();expect(value.stage1).toBe('BLOCKED');expect(value.execution_permitted).toBe(false);
 expect(value.weekly.weekly_qualified_trade_count).toBeNull();expect(value.approved_real_strategies).toBe(0);
 await page.goto('/trading');const panel=page.getByRole('region',{name:'B+ 전략·위험·주간 규정 관제'});
 await expect(panel.getByText(/주간 인정 거래: 미확인/)).toBeVisible();
 await expect(panel.getByText(/초기 자산 -6% SOFT_PAUSE/)).toBeVisible();
 await expect(panel.getByText(/승인된 실데이터 전략: 0개/)).toBeVisible();
});
test('numeric ML evidence is synthetic and real-model adoption stays blocked',async({page,request})=>{
 const r=await request.get('http://127.0.0.1:8000/api/v1/trading/bplus/numeric');expect(r.ok()).toBeTruthy();
 const body=await r.json();expect(body.validated_models).toBe(0);expect(body.calibrated_real_probability).toBeNull();expect(body.execution_permitted).toBe(false);
 await page.goto('/trading');const region=page.getByRole('region',{name:'B+ 정량 모델 검증'});
 await expect(region.getByText(/실데이터 승인 모델 0개/)).toBeVisible();
 await expect(region.getByText(/합성 QA 868행/)).toBeVisible();
 await expect(region.getByRole('table')).toBeVisible();
});
test('actual MNQ archive models stay exploratory and show missing historical news',async({page,request})=>{
 const response=await request.get('http://127.0.0.1:8000/api/v1/trading/bplus/exploratory');expect(response.ok()).toBeTruthy();
 const body=await response.json();expect(body.actual_models_trained).toBe(24);expect(body.pit_certified).toBe(false);expect(body.execution_permitted).toBe(false);
 await page.goto('/trading');const panel=page.getByRole('region',{name:'MNQ 실데이터 탐색 연구'});
 await expect(panel.getByText(/실제 자료 학습 모델 24개/)).toBeVisible();await expect(panel.getByRole('table')).toBeVisible();
 await expect(panel.getByText(/UNAVAILABLE_NO_ARCHIVED_FEATURE_GROUP/)).toBeVisible();
});
test('core tree models show development evidence and no independent final approval',async({page,request})=>{
 const r=await request.get('http://127.0.0.1:8000/api/v1/trading/bplus/core-ml');expect(r.ok()).toBeTruthy();
 const body=await r.json();expect(body.models_trained).toBe(24);expect(body.old_966_reused).toBe(false);expect(body.approved_models).toBe(0);
 await page.goto('/trading');const panel=page.getByRole('region',{name:'핵심 ML 개발 검증'});
 await expect(panel.getByText(/실제 학습 모델 24개/)).toBeVisible();await expect(panel.getByText(/기존 966행 홀드아웃 재사용 금지/)).toBeVisible();
 await expect(panel.getByRole('table')).toBeVisible();
});
test('R1 reports zero live evidence separately from actual CFA archive fits',async({page,request})=>{
 const r=await request.get('http://127.0.0.1:8000/api/v1/trading/bplus/r1');expect(r.ok()).toBeTruthy();const body=await r.json();
 expect(body.actual_forward_rows).toBe(0);expect(body.actual_nq_rows).toBe(0);expect(body.new_models).toBe(12);expect(body.approved_models).toBe(0);
 await page.goto('/trading');const panel=page.getByRole('region',{name:'R1 Forward·NQ·CFA 검증'});
 await expect(panel.getByText(/실제 Forward 수신 0행/)).toBeVisible();await expect(panel.getByRole('table')).toBeVisible();
});
