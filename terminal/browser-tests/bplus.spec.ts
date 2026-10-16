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
